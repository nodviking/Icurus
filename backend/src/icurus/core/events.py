"""Project events (WS /projects/{id}/events): run progress, presence and notifications.

In-process fan-out by default; with ICURUS_QUEUE=redis the events also cross processes through
Redis pub/sub, so a separate worker's progress reaches the API's WebSockets.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict

from icurus.core.config import settings

log = logging.getLogger("icurus.events")


class Broker:
    def __init__(self):
        self.subs: dict[str, set[asyncio.Queue]] = defaultdict(set)
        self.loop: asyncio.AbstractEventLoop | None = None
        self._redis = None

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    def subscribe(self, project_id: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self.subs[project_id].add(q)
        return q

    def unsubscribe(self, project_id: str, q: asyncio.Queue) -> None:
        self.subs[project_id].discard(q)

    def _deliver(self, project_id: str, event: dict) -> None:
        for q in list(self.subs.get(project_id, ())):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                log.warning("dropping event for a slow subscriber")

    def publish(self, project_id: str, event: dict) -> None:
        """Safe to call from any thread."""
        if settings().queue == "redis":
            self._redis_publish(project_id, event)
            return
        if self.loop and self.loop.is_running():
            try:
                running = asyncio.get_running_loop()
            except RuntimeError:
                running = None
            if running is self.loop:
                self._deliver(project_id, event)
            else:
                self.loop.call_soon_threadsafe(self._deliver, project_id, event)

    def _redis_publish(self, project_id: str, event: dict) -> None:
        import redis

        if self._redis is None:
            self._redis = redis.Redis.from_url(settings().redis_url)
        self._redis.publish(f"icurus:events:{project_id}", json.dumps(event, default=str))

    async def redis_relay(self) -> None:
        """API side of Redis mode: forward every project's events to local subscribers."""
        import redis.asyncio as aredis

        r = aredis.Redis.from_url(settings().redis_url)
        ps = r.pubsub()
        await ps.psubscribe("icurus:events:*")
        async for m in ps.listen():
            if m.get("type") == "pmessage":
                pid = m["channel"].decode().rsplit(":", 1)[1]
                self._deliver(pid, json.loads(m["data"]))


broker = Broker()
