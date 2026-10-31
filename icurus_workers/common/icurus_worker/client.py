"""Backend-side client for the worker protocol. Drop-in for ``icurus.workers`` in the backend (Section 7.1):
on-demand health cached 5 min, offline after two failures (rechecked after 10 min), polling at 2, 4, 8 then
every 10 s until the deadline, and a monthly request counter that warns at 70% of the ngrok quota."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from .auth import sign

log = logging.getLogger("icurus_worker.client")
TERMINAL = {"succeeded", "failed", "cancelled"}


@dataclass
class WorkerEndpoint:
    name: str  # terra | helios | cosmos
    base_url: str  # https://<static-domain>.ngrok-free.app
    token: str
    secret: str
    monthly_quota: int = 20_000
    _health: dict[str, Any] | None = None
    _health_at: float = 0.0
    _failures: int = 0
    _offline_until: float = 0.0
    _requests: dict[str, int] = field(default_factory=dict)


class WorkerClient:
    HEALTH_TTL_S = 300
    OFFLINE_RECHECK_S = 600

    def __init__(self, endpoints: list[WorkerEndpoint], timeout: float = 30.0):
        self.endpoints = {e.name: e for e in endpoints}
        self.timeout = timeout

    @classmethod
    def from_env(cls, names: tuple[str, ...] = ("terra", "helios", "cosmos")) -> "WorkerClient":
        """ICURUS_WORKER_<NAME>_URL / _TOKEN / _SECRET for each worker; unset workers are simply absent
        (the planner then treats their capabilities as offline, Section 11.7)."""
        import os

        eps = []
        for n in names:
            p = f"ICURUS_WORKER_{n.upper()}_"
            url, tok, sec = os.environ.get(p + "URL"), os.environ.get(p + "TOKEN"), os.environ.get(p + "SECRET")
            if url and tok and sec:
                eps.append(WorkerEndpoint(n, url, tok, sec))
        return cls(eps)

    async def _request(self, w: WorkerEndpoint, method: str, path: str, body: Any = None) -> httpx.Response:
        raw = b"" if body is None else json.dumps(body).encode()
        headers = {"Authorization": f"Bearer {w.token}", "Content-Type": "application/json",
                   "ngrok-skip-browser-warning": "1", "User-Agent": "icurus-backend/1.0",
                   **sign(w.secret, method, path, raw)}
        month = time.strftime("%Y-%m")
        w._requests[month] = w._requests.get(month, 0) + 1
        if w._requests[month] == int(0.7 * w.monthly_quota):
            log.warning("worker %s reached 70%% of its monthly tunnel request quota", w.name)
        async with httpx.AsyncClient(timeout=self.timeout) as c:
            return await c.request(method, w.base_url.rstrip("/") + path, content=raw, headers=headers)

    async def health(self, name: str, force: bool = False) -> dict[str, Any] | None:
        w = self.endpoints[name]
        now = time.time()
        if not force and w._offline_until > now:
            return None
        if not force and w._health is not None and now - w._health_at < self.HEALTH_TTL_S:
            return w._health
        try:
            r = await self._request(w, "GET", "/v1/health")
            r.raise_for_status()
            w._health, w._health_at, w._failures = r.json(), now, 0
            return w._health
        except Exception as exc:  # noqa: BLE001
            w._failures += 1
            log.info("health of %s failed (%s)", name, exc)
            if w._failures >= 2:
                w._offline_until, w._health = now + self.OFFLINE_RECHECK_S, None
            return None

    async def capabilities(self, name: str) -> list[dict[str, Any]]:
        r = await self._request(self.endpoints[name], "GET", "/v1/capabilities")
        r.raise_for_status()
        return r.json()["capabilities"]

    async def submit(self, name: str, task: dict[str, Any]) -> dict[str, Any]:
        r = await self._request(self.endpoints[name], "POST", "/v1/tasks", task)
        if r.status_code not in (200, 202):
            raise WorkerCallError(r.status_code, r.json().get("error", {}))
        return r.json()

    async def status(self, name: str, task_id: str) -> dict[str, Any]:
        r = await self._request(self.endpoints[name], "GET", f"/v1/tasks/{task_id}")
        if r.status_code != 200:
            raise WorkerCallError(r.status_code, r.json().get("error", {}))
        return r.json()

    async def cancel(self, name: str, task_id: str) -> dict[str, Any]:
        r = await self._request(self.endpoints[name], "POST", f"/v1/tasks/{task_id}/cancel")
        return r.json()

    async def unload(self, name: str, model_id: str) -> dict[str, Any]:
        r = await self._request(self.endpoints[name], "POST", f"/v1/models/{model_id}/unload")
        return r.json()

    async def run(self, name: str, task: dict[str, Any], on_update=None) -> dict[str, Any]:
        """Submit and poll with back-off (2, 4, 8, then every 10 s) until done or the deadline passes."""
        state = await self.submit(name, task)
        deadline = time.time() + int(task.get("deadline_s", 600)) + 30
        delays = [2, 4, 8]
        i = 0
        while state["status"] not in TERMINAL:
            if time.time() > deadline:
                await self.cancel(name, task["task_id"])
                raise WorkerCallError(504, {"code": "deadline_exceeded", "message": "worker task deadline passed"})
            await asyncio.sleep(delays[i] if i < len(delays) else 10)
            i += 1
            state = await self.status(name, task["task_id"])
            if on_update:
                on_update(state)
        return state


class WorkerCallError(Exception):
    def __init__(self, status: int, error: dict[str, Any]):
        super().__init__(f"{status} {error.get('code')}: {error.get('message')}")
        self.status = status
        self.error = error
