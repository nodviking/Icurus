"""Worker health on demand (spec p. 38 §11.4): checked only when needed, cached for 5 minutes,
offline after two consecutive failures and rechecked after 10 minutes; each check updates the
`workers` table, counts against the monthly request budget, and publishes worker_state when the
state changes. The signed client is the worker package's own (icurus_worker)."""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from icurus.core.config import settings
from icurus.db.models import Worker
from icurus.db.session import maker

log = logging.getLogger("icurus.workers")
_cache: dict[str, tuple[float, str, dict | None]] = {}
_failures: dict[str, int] = {}
STATE = {"ready": "online", "degraded": "degraded", "busy": "busy", "ok": "online", "loaded": "online"}


async def _probe(name: str) -> dict | None:
    from icurus.execution.runners import _get_worker_client

    client = _get_worker_client()
    if name not in client.endpoints:
        return None
    return await client.health(name, force=True)


async def check(name: str, force: bool = False, probe=None) -> str:
    """The worker's state: online, busy, degraded, offline or not_configured."""
    s = settings()
    if not s.worker_urls().get(name):
        await _store(name, "not_configured", None, None)
        return "not_configured"
    now = time.monotonic()
    if not force and name in _cache:
        at, state, _ = _cache[name]
        ttl = s.worker_offline_recheck_s if state == "offline" else s.worker_health_ttl_s
        if now - at < ttl:
            return state
    health = await (probe or _probe)(name)
    if health is None:
        _failures[name] = _failures.get(name, 0) + 1
        state = "offline" if _failures[name] >= 2 else (_cache.get(name, (0, "degraded", None))[1])
        err = {"message": "no answer from /v1/health", "at": datetime.now(UTC).isoformat()}
    else:
        _failures[name] = 0
        state = STATE.get(health.get("state") or health.get("status"), "degraded")
        err = None
    _cache[name] = (now, state, health)
    await _store(name, state, health, err, count=True)
    return state


async def _store(name: str, state: str, health: dict | None, err: dict | None, count: bool = False) -> None:
    from icurus.core.events import broker

    async with maker()() as db:
        w = await db.get(Worker, name)
        if w is None:
            w = Worker(id=name, name=name.title(), url="", state=state, requests_month=0)
            db.add(w)
        changed = w.state != state
        w.state = state
        w.url = "configured" if settings().worker_urls().get(name) else ""  # never the secret URL itself
        if health is not None:
            w.last_health = _public(health)
        if err is not None:
            w.last_error = err
        if count:
            w.requests_month = (w.requests_month or 0) + 1
            limit = settings().worker_month_requests
            if w.requests_month >= settings().worker_quota_warn * limit:
                log.warning("worker %s has used %d of %d tunnel requests this month", name, w.requests_month, limit)
        await db.commit()
    if changed:
        from icurus.db.models import Project

        async with maker()() as db:
            for pid in (await db.scalars(select(Project.id).where(Project.deleted_at.is_(None)))).all():
                broker.publish(pid, {"type": "worker_state", "worker_id": name, "state": state})


def _public(health: dict[str, Any]) -> dict[str, Any]:
    keep = ("worker", "state", "mode", "worker_version", "protocol_version", "uptime_s", "capabilities_runnable", "queue_length")
    out = {k: health.get(k) for k in keep if k in health}
    out["gpus"] = [{"name": g.get("name"), "memory_free_mb": g.get("memory_free_mb")} for g in health.get("gpus", [])]
    st = health.get("self_test") or {}
    out["self_test"] = {cid: bool(r.get("passed")) for cid, r in (st.get("results") or {}).items()}
    return out


async def states() -> dict[str, str]:
    """Health for selection (availability term): checked on demand, cached."""
    return {name: await check(name) for name in ("terra", "helios", "cosmos")}
