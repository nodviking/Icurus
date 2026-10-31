"""The executor (spec p. 35 §10.2).

Topological order; independent tasks run concurrently with per-host limits (eight concurrent
fetches per data source, one task per worker GPU). Every task has a content key (capability id
and version, parameters, input keys, project id and data version, Q-5); results are cached in the
object store with a lifetime by data kind. Timeout is twice the capability's p95; one retry with
jittered back-off on transient errors. A failed task fails only what depends on it: finished
results are kept and the gap is named. Cancel stops pending tasks and keeps finished results.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from icurus.capabilities.registry import Registry
from icurus.data.base import ttl_for
from icurus.engine.errors import EngineError
from icurus.planning.compiler import TaskGraph, TaskSpec

log = logging.getLogger("icurus.execution")
TRANSIENT = {"provider_busy", "worker_busy", "rate_limited", "transient"}
DATA_CONCURRENCY = 8

Runner = Callable[[TaskSpec, dict[str, Any]], Awaitable[dict[str, Any]]]
Emit = Callable[[dict[str, Any]], Awaitable[None] | None]


@dataclass
class TaskResult:
    task: TaskSpec
    status: str  # succeeded | failed | cancelled | skipped
    output: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    cache_key: str = ""
    from_cache: bool = False
    timings: dict[str, float] = field(default_factory=dict)


@dataclass
class Run:
    graph: TaskGraph
    results: dict[str, TaskResult]

    def gaps(self) -> list[str]:
        out = []
        for r in self.results.values():
            if r.status in ("failed", "skipped", "cancelled"):
                why = (r.error or {}).get("message") or r.status
                out.append(f"{r.task.capability} ({r.task.id}): {why}")
        return out

    def answered(self, ask_index: int) -> bool:
        tid = self.graph.roots.get(ask_index)
        return bool(tid) and self.results[tid].status == "succeeded"


class TaskCache:
    """Object-store cache of task outputs: `cache/tasks/<key>.json` with an expiry."""

    def __init__(self, store_fn=None) -> None:
        self._store_fn = store_fn

    def _s(self):
        if self._store_fn:
            return self._store_fn()
        from icurus.core.storage import store

        return store()

    def get(self, key: str) -> dict[str, Any] | None:
        loc = f"cache/tasks/{key}.json"
        s = self._s()
        if not s.exists(loc):
            return None
        blob = json.loads(s.get_bytes(loc))
        if blob["expires"] is not None and blob["expires"] < time.time():
            return None
        return blob["output"]

    def put(self, key: str, output: dict[str, Any], ttl_s: int | None) -> None:
        self._s().put_bytes(f"cache/tasks/{key}.json", json.dumps({"expires": time.time() + ttl_s if ttl_s is not None else None, "output": output}, default=str).encode())


def content_key(t: TaskSpec, input_keys: dict[str, str], project_id: str, data_version: str) -> str:
    """Q-5: the project and the data version are part of the key, so a demo Project's outputs never
    answer another Project's question."""
    blob = json.dumps([t.capability, t.version, t.params, sorted(input_keys.items()), project_id, data_version], sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()


class Executor:
    def __init__(
        self,
        registry: Registry,
        runner: Runner,
        project_id: str,
        data_version: str = "1",
        cache: TaskCache | None = None,
        emit: Emit | None = None,
        cancel: asyncio.Event | None = None,
        record: Callable[[TaskResult], Awaitable[None]] | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.registry, self.runner, self.project_id, self.data_version = registry, runner, project_id, data_version
        self.cache = cache or TaskCache()
        self.emit, self.cancel, self.record, self.sleep = emit, cancel or asyncio.Event(), record, sleep
        self.limits: dict[str, asyncio.Semaphore] = {}

    def _limit(self, t: TaskSpec) -> asyncio.Semaphore:
        key = t.capability if t.host == "backend" else f"gpu:{t.host}"
        if key not in self.limits:
            self.limits[key] = asyncio.Semaphore(DATA_CONCURRENCY if t.host == "backend" else 1)
        return self.limits[key]

    async def _emit(self, e: dict[str, Any]) -> None:
        if self.emit:
            r = self.emit(e)
            if asyncio.iscoroutine(r):
                await r

    def _ttl(self, t: TaskSpec, inputs: list[TaskResult]) -> int | None:
        from icurus.data.connectors import CONNECTORS

        c = CONNECTORS.get(t.capability)
        if c is not None:
            return ttl_for(c.ttl_kind)
        ttls = [self._ttl(r.task, []) for r in inputs]
        known = [x for x in ttls if x is not None]
        return min(known) if known else ttl_for("archive")

    async def _run_one(self, t: TaskSpec, deps: dict[str, TaskResult]) -> TaskResult:
        cap = self.registry.by_id(t.capability)
        title = cap.title if cap else t.capability
        if self.cancel.is_set():
            return TaskResult(t, "cancelled", error={"code": "cancelled", "message": "cancelled before it started"})
        failed = [d for d in deps.values() if d.status != "succeeded"]
        if failed:
            return TaskResult(t, "skipped", error={"code": "input_unavailable", "message": f"its input {failed[0].task.capability} did not finish"})
        key = content_key(t, {k: deps[v.split(".")[0]].cache_key for k, v in t.inputs.items()}, self.project_id, self.data_version)
        if hit := self.cache.get(key):
            await self._emit({"type": "task_finished", "task_id": t.id, "title": title, "capability": t.capability, "host": t.host, "cached": True})
            return TaskResult(t, "succeeded", hit, cache_key=key, from_cache=True)
        timeout = 2 * (cap.latency_s.p95 if cap else 60)
        inputs = {name: deps[ref.split(".")[0]].output for name, ref in t.inputs.items()}
        await self._emit({"type": "task_started", "task_id": t.id, "title": title, "capability": t.capability, "kind": cap.kind if cap else None, "host": t.host})
        t0 = time.monotonic()
        last: dict[str, Any] | None = None
        for attempt in range(2):
            try:
                async with self._limit(t):
                    out = await self._until_cancel(asyncio.wait_for(self.runner(t, inputs), timeout))
                self.cache.put(key, out, self._ttl(t, list(deps.values())))
                ms = time.monotonic() - t0
                await self._emit({"type": "task_finished", "task_id": t.id, "title": title, "capability": t.capability, "host": t.host, "seconds": round(ms, 2)})
                return TaskResult(t, "succeeded", out, cache_key=key, timings={"run_s": round(ms, 3), "attempts": attempt + 1})
            except asyncio.CancelledError:
                await self._emit({"type": "task_failed", "task_id": t.id, "title": title, "capability": t.capability, "host": t.host, "message": "cancelled"})
                return TaskResult(t, "cancelled", error={"code": "cancelled", "message": "cancelled while running"}, cache_key=key)
            except TimeoutError:
                last = {"code": "deadline_exceeded", "message": f"took longer than {timeout:g} s"}
            except EngineError as e:
                last = e.to_dict()
                if e.code not in TRANSIENT:
                    break
            except Exception as e:
                log.warning("task %s %s failed", t.id, t.capability, exc_info=True)
                last = {"code": "task_failed", "message": str(e) or type(e).__name__}
                break
            if attempt == 0 and (last or {}).get("code") in TRANSIENT | {"deadline_exceeded"}:
                await self.sleep(random.uniform(0.5, 1.5))
                continue
            break
        await self._emit({"type": "task_failed", "task_id": t.id, "title": title, "capability": t.capability, "host": t.host, "message": (last or {}).get("message", "")})
        return TaskResult(t, "failed", error=last, cache_key=key, timings={"run_s": round(time.monotonic() - t0, 3)})

    async def _until_cancel(self, coro):
        """Runs `coro` unless Cancel comes first; then the work is cancelled."""
        work = asyncio.ensure_future(coro)
        stop = asyncio.ensure_future(self.cancel.wait())
        done, _ = await asyncio.wait({work, stop}, return_when=asyncio.FIRST_COMPLETED)
        if work in done:
            stop.cancel()
            return work.result()
        work.cancel()
        raise asyncio.CancelledError

    async def run(self, graph: TaskGraph) -> Run:
        by_id = graph.by_id()
        futures: dict[str, asyncio.Task[TaskResult]] = {}

        async def go(t: TaskSpec) -> TaskResult:
            deps = {}
            for ref in t.inputs.values():
                dep_id = ref.split(".")[0]
                deps[dep_id] = await futures[dep_id]
            r = await self._run_one(t, deps)
            if self.record:
                await self.record(r)
            return r

        for t in graph.tasks:  # compiled in dependency order
            for ref in t.inputs.values():
                if ref.split(".")[0] not in by_id:
                    raise EngineError("plan_invalid", f"{t.id} reads {ref}, which the plan does not have")
            futures[t.id] = asyncio.create_task(go(t))
        results = {tid: await f for tid, f in futures.items()}
        return Run(graph, results)
