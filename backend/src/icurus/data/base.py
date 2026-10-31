"""The connector interface (spec p. 46 §14), data products, the cache (Table 28, p. 47) and per
source rate limits.

Connectors return typed data kinds and never format numbers for display. Products are cached in
the object store under `cache/data/` with an index row in `data_cache`; near a source's rate
limit a connector serves its last cached product with a warning instead of failing.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from icurus.core.config import settings
from icurus.engine.errors import EngineError
from icurus.understand.schema import TimeSpec
from icurus.understand.timeparse import Interval

log = logging.getLogger("icurus.data")

# required keys of each data kind's payload (WP-14 ingest checks capability outputs the same way)
PAYLOAD_KEYS: dict[str, tuple[str, ...]] = {
    "index_series": ("times", "values", "unit", "measurand"),
    "flux_timeseries": ("times", "values", "unit", "measurand"),
    "point_timeseries": ("times", "variables", "lat", "lon"),
    "event_catalogue": ("events",),
    "station_list": ("stations",),
    "object_list_with_geometry": ("objects",),
    "object_list": ("objects",),
    "gridded_field_2d": ("points", "unit", "measurand"),
    "gridded_field_3d": ("times", "lats", "lons", "values", "unit"),
    "gridded_field_4d": ("times", "depths", "lats", "lons", "values", "unit"),
    "astrometry_record": ("sources",),
    "galaxy_cutout": ("image_key", "ra", "dec", "pixscale_arcsec"),
    "morphology_vector": ("fractions",),
    "target": ("name", "frame", "coordinates"),
    "text_records": ("records",),
}


@dataclass
class RateLimit:
    per_minute: int | None = None
    per_hour: int | None = None
    per_day: int | None = None


@dataclass
class DataProduct:
    kind: str
    source: str  # capability id
    data: dict[str, Any]
    licence: str
    attribution: str
    fetched_at: str
    params: dict[str, Any] = field(default_factory=dict)
    cache_key: str = ""
    from_cache: bool = False
    warnings: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        missing = [k for k in PAYLOAD_KEYS.get(self.kind, ()) if k not in self.data]
        if missing:
            raise EngineError("input_unavailable", f"{self.source} returned a {self.kind} without {', '.join(missing)}.")

    def to_json(self) -> dict[str, Any]:
        return {k: getattr(self, k) for k in ("kind", "source", "data", "licence", "attribution", "fetched_at", "params", "cache_key", "warnings")}

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> DataProduct:
        return cls(**{k: d[k] for k in ("kind", "source", "data", "licence", "attribution", "fetched_at", "params", "cache_key")}, warnings=list(d.get("warnings", [])))


class RateLimited(EngineError):
    def __init__(self, source: str):
        super().__init__("provider_busy", f"{source} is at its request limit.", recovery="Try again in a minute.", retry_after=60)


# ---------- rate limits ----------


class Limiter:
    """Fixed-window counters per source, in process. `RedisLimiter` shares them between the API
    and the worker (spec p. 46 for Open-Meteo)."""

    def __init__(self, clock=time.time) -> None:
        self.clock = clock
        self.counts: dict[str, int] = {}

    def _windows(self, source: str, limit: RateLimit) -> list[tuple[str, int, int]]:
        t = int(self.clock())
        out = []
        for attr, span in (("per_minute", 60), ("per_hour", 3600), ("per_day", 86400)):
            cap = getattr(limit, attr)
            if cap is not None:
                out.append((f"rate:{source}:{span}:{t // span}", cap, span))
        return out

    async def allow(self, source: str, limit: RateLimit) -> bool:
        w = self._windows(source, limit)
        if any(self.counts.get(k, 0) >= cap for k, cap, _ in w):
            return False
        for k, _, _ in w:
            self.counts[k] = self.counts.get(k, 0) + 1
        return True


class RedisLimiter(Limiter):
    def __init__(self, redis, clock=time.time) -> None:
        super().__init__(clock)
        self.r = redis

    async def allow(self, source: str, limit: RateLimit) -> bool:
        w = self._windows(source, limit)
        for k, cap, _ in w:
            if int(await self.r.get(k) or 0) >= cap:
                return False
        for k, _, span in w:
            await self.r.incr(k)
            await self.r.expire(k, span)
        return True


_limiter: Limiter | None = None


def limiter() -> Limiter:
    global _limiter
    if _limiter is None:
        if settings().queue == "redis":
            from redis.asyncio import Redis

            _limiter = RedisLimiter(Redis.from_url(settings().redis_url))
        else:
            _limiter = Limiter()
    return _limiter


def set_limiter(x: Limiter | None) -> None:
    global _limiter
    _limiter = x


# ---------- cache ----------


def now() -> datetime:
    """The connectors' clock; tests pin it."""
    return datetime.now(UTC)


def ttl_for(kind: str) -> int | None:
    """Table 28: realtime 5 min, forecast 1 h, recent 6 h, archive 30 days, static until release."""
    return settings().cache_ttl.get(kind)


def is_recent(end: datetime, days: int = 30) -> bool:
    return end >= now() - timedelta(days=days)


class Cache:
    PREFIX = "cache/data/"

    def _store(self):
        from icurus.core.storage import store

        return store()

    def get(self, key: str, allow_expired: bool = False) -> DataProduct | None:
        s = self._store()
        loc = self.PREFIX + key + ".json"
        if not s.exists(loc):
            return None
        blob = json.loads(s.get_bytes(loc))
        exp = blob.get("expires_at")
        if exp is not None and not allow_expired and datetime.fromisoformat(exp) < datetime.now(UTC):
            return None
        p = DataProduct.from_json(blob["product"])
        p.from_cache = True
        return p

    async def put(self, p: DataProduct, ttl_s: int | None) -> None:
        loc = self.PREFIX + p.cache_key + ".json"
        expires = (datetime.now(UTC) + timedelta(seconds=ttl_s)).isoformat() if ttl_s is not None else None
        raw = json.dumps({"expires_at": expires, "product": p.to_json()}).encode()
        self._store().put_bytes(loc, raw)
        await _index(p, loc, expires, len(raw))


async def _index(p: DataProduct, loc: str, expires: str | None, size: int) -> None:
    try:
        from sqlalchemy.dialects.postgresql import insert

        from icurus.db.models import DataCache
        from icurus.db.session import maker

        t = DataCache.__table__
        values = {"key": p.cache_key, "source": p.source, "params_hash": p.cache_key.rsplit(":", 1)[-1], "location": loc, "expires_at": datetime.fromisoformat(expires) if expires else None, "bytes": size}
        async with maker()() as db:
            await db.execute(insert(t).values(**values).on_conflict_do_update(index_elements=[t.c.key], set_=values))
            await db.commit()
    except Exception:
        log.warning("data cache index not written for %s", p.cache_key, exc_info=True)


_cache = Cache()


# ---------- the connector ----------


def params_hash(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:24]


class Connector:
    id: str
    produces: str
    licence: str
    attribution: str
    rate: RateLimit = RateLimit()
    ttl_kind: str = "realtime"

    def cache_key(self, target: dict | None, interval: Interval | None, params: dict) -> str:
        t = {k: target.get(k) for k in ("name", "frame", "coordinates", "geometry")} if target else None
        iv = interval.iso() if interval else None
        return f"{self.id}:{params_hash(t, iv, params)}"

    def ttl(self, interval: Interval | None, params: dict) -> int | None:
        return ttl_for(self.ttl_kind)

    async def get(self, target: dict | None, interval: Interval | None, params: dict | None = None) -> DataProduct:
        """Cached fetch: fresh cache first; at the rate limit, stale cache with a warning."""
        params = params or {}
        key = self.cache_key(target, interval, params)
        if hit := _cache.get(key):
            return hit
        if not await limiter().allow(getattr(self, "rate_group", self.id), self.rate):
            if stale := _cache.get(key, allow_expired=True):
                stale.warnings.append(f"{self.id} is at its request limit; showing data fetched at {stale.fetched_at}.")
                return stale
            raise RateLimited(self.id)
        data = await self.fetch(target, interval, params)
        p = DataProduct(self.produces, self.id, data, self.licence, self.attribution, now().isoformat(), params, key)
        await _cache.put(p, self.ttl(interval, params))
        return p

    async def fetch(self, target: dict | None, interval: Interval | None, params: dict) -> dict[str, Any]:
        raise NotImplementedError


def interval_of(spec: TimeSpec | Interval | None, now: datetime | None = None) -> Interval | None:
    if spec is None or isinstance(spec, Interval):
        return spec
    from icurus.understand.timeparse import parse

    return parse(spec, now or datetime.now(UTC))
