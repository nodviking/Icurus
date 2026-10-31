"""Token scheduling (spec p. 34 §9.6, p. 16).

One token bucket per model refilled at the provider's per-minute rate, a request bucket, and daily
counters. Requests wait in a priority queue: Base first (the user is waiting in a chat), then
Mild, then Deep. Deep only takes tokens when no Base or Mild work is queued, so a long report never
starves other users; when the day's budget passes 90%, new Deep work is refused and Base continues.
The provider's `x-ratelimit-*` headers correct the buckets after every call.

State lives in a store: in process by default, in Redis when jobs run in a separate worker
(`queue = "redis"`), so the API and the arq worker share one budget.
"""

from __future__ import annotations

import asyncio
import heapq
import itertools
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

from icurus.engine.errors import EngineError

PRIORITY = {"base": 0, "mild": 1, "deep": 2}
DEEP_DAILY_CUTOFF = 0.9


@dataclass
class Bucket:
    tokens: float
    requests: float
    at: float  # clock time of the last refill


@dataclass
class Day:
    date: str
    tokens: int = 0
    requests: int = 0
    by_mode: dict[str, int] = field(default_factory=dict)


class Store(Protocol):
    async def bucket(self, model: str) -> Bucket | None: ...
    async def save_bucket(self, model: str, b: Bucket) -> None: ...
    async def day(self, date: str) -> Day: ...
    async def add_day(self, date: str, tokens: int, requests: int, mode: str) -> None: ...


class MemoryStore:
    def __init__(self) -> None:
        self.buckets: dict[str, Bucket] = {}
        self.days: dict[str, Day] = {}

    async def bucket(self, model: str) -> Bucket | None:
        return self.buckets.get(model)

    async def save_bucket(self, model: str, b: Bucket) -> None:
        self.buckets[model] = b

    async def day(self, date: str) -> Day:
        return self.days.setdefault(date, Day(date))

    async def add_day(self, date: str, tokens: int, requests: int, mode: str) -> None:
        d = await self.day(date)
        d.tokens += tokens
        d.requests += requests
        d.by_mode[mode] = d.by_mode.get(mode, 0) + tokens


class RedisStore:
    """Keys `llm:bucket:<model>` (hash) and `llm:day:<yyyy-mm-dd>` (hash, expires after two days)."""

    def __init__(self, redis) -> None:  # redis.asyncio.Redis
        self.r = redis

    async def bucket(self, model: str) -> Bucket | None:
        h = await self.r.hgetall(f"llm:bucket:{model}")
        if not h:
            return None
        g = {(k.decode() if isinstance(k, bytes) else k): float(v) for k, v in h.items()}
        return Bucket(g["tokens"], g["requests"], g["at"])

    async def save_bucket(self, model: str, b: Bucket) -> None:
        await self.r.hset(f"llm:bucket:{model}", mapping={"tokens": b.tokens, "requests": b.requests, "at": b.at})

    async def day(self, date: str) -> Day:
        h = await self.r.hgetall(f"llm:day:{date}")
        g = {(k.decode() if isinstance(k, bytes) else k): int(v) for k, v in h.items()}
        return Day(date, g.pop("tokens", 0), g.pop("requests", 0), {k.removeprefix("mode:"): v for k, v in g.items() if k.startswith("mode:")})

    async def add_day(self, date: str, tokens: int, requests: int, mode: str) -> None:
        key = f"llm:day:{date}"
        await self.r.hincrby(key, "tokens", tokens)
        await self.r.hincrby(key, "requests", requests)
        await self.r.hincrby(key, f"mode:{mode}", tokens)
        await self.r.expire(key, 2 * 86400)


@dataclass
class Grant:
    model: str
    estimate: int
    mode: str


class TokenScheduler:
    def __init__(
        self,
        tpm: int,
        tpd: int,
        rpm: int,
        rpd: int,
        store: Store | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        today: Callable[[], str] = lambda: datetime.now(UTC).date().isoformat(),
    ) -> None:
        self.tpm, self.tpd, self.rpm, self.rpd = tpm, tpd, rpm, rpd
        self.store: Store = store or MemoryStore()
        self.clock, self.sleep, self.today = clock, sleep, today
        self._queue: list[tuple[int, int]] = []
        self._seq = itertools.count()
        self._lock = asyncio.Lock()

    async def _refilled(self, model: str) -> Bucket:
        now = self.clock()
        b = await self.store.bucket(model) or Bucket(self.tpm, self.rpm, now)
        dt = max(0.0, now - b.at)
        b.tokens = min(self.tpm, b.tokens + dt * self.tpm / 60)
        b.requests = min(self.rpm, b.requests + dt * self.rpm / 60)
        b.at = now
        return b

    async def acquire(self, model: str, estimate: int, mode: str = "base") -> Grant:
        """Waits for room in the minute buckets; refuses at once when the day is used up."""
        if estimate > self.tpm:
            raise EngineError("request_too_large", "This step needs more tokens than one minute allows.")
        day = await self.store.day(self.today())
        if mode == "deep" and day.tokens >= DEEP_DAILY_CUTOFF * self.tpd:
            raise EngineError("deep_unavailable", "Deep Research is paused for today because the language model budget is nearly used. Base and Mild answers still work.")
        if day.tokens + estimate > self.tpd or day.requests + 1 > self.rpd:
            raise EngineError("provider_busy", "The language model budget for today is used up. Try again tomorrow.")
        entry = (PRIORITY.get(mode, 0), next(self._seq))
        heapq.heappush(self._queue, entry)
        try:
            while True:
                async with self._lock:
                    if self._queue[0] == entry:
                        b = await self._refilled(model)
                        if b.tokens >= estimate and b.requests >= 1:
                            b.tokens -= estimate
                            b.requests -= 1
                            await self.store.save_bucket(model, b)
                            heapq.heappop(self._queue)
                            return Grant(model, estimate, mode)
                        wait = max((estimate - b.tokens) * 60 / self.tpm, (1 - b.requests) * 60 / self.rpm, 0.05)
                    else:
                        wait = 0.05
                await self.sleep(wait)
        except BaseException:
            if entry in self._queue:
                self._queue.remove(entry)
                heapq.heapify(self._queue)
            raise

    async def settle(self, grant: Grant, used: int, headers: dict[str, str] | None = None) -> None:
        """Returns unused estimate to the bucket, counts the day, and trusts the provider's view."""
        b = await self._refilled(grant.model)
        b.tokens = min(self.tpm, b.tokens + max(0, grant.estimate - used))
        if headers:
            if (rt := headers.get("x-ratelimit-remaining-tokens")) is not None:
                b.tokens = min(b.tokens, float(rt))
            if (rr := headers.get("x-ratelimit-remaining-requests")) is not None:
                b.requests = min(b.requests, float(rr))
        await self.store.save_bucket(grant.model, b)
        await self.store.add_day(self.today(), used, 1, grant.mode)

    async def snapshot(self, model: str) -> dict:
        b = await self._refilled(model)
        d = await self.store.day(self.today())
        return {
            "model": model,
            "minute": {"tokens_available": round(b.tokens), "tokens_limit": self.tpm, "requests_available": round(b.requests), "requests_limit": self.rpm},
            "day": {"date": d.date, "tokens_used": d.tokens, "tokens_limit": self.tpd, "requests_used": d.requests, "requests_limit": self.rpd, "by_mode": d.by_mode},
            "deep_available": d.tokens < DEEP_DAILY_CUTOFF * self.tpd,
            "queued": len(self._queue),
        }
