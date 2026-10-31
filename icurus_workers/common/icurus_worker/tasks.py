"""Asynchronous task execution with idempotent submission, one task per GPU at a time, deadlines and
cooperative cancellation (ICU-BE-003 Sections 10.2 and 11.5)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import shutil
import threading
import time
from pathlib import Path
from typing import Any

from . import gpu
from .capabilities import Cancelled, Capability, RawResult, RunContext
from .errors import WorkerError, from_exception
from .io import key_from_url, sha256_file, upload
from .models import LazyRegistry
from .protocol import TERMINAL, TaskRequest

log = logging.getLogger("icurus_worker.tasks")

MOCK_WARNING = "MOCK RESULT: synthetic values produced with MODEL_MODE=mock for API testing; not a model prediction."


def _request_hash(req: TaskRequest) -> str:
    # put_url signatures change on every re-issue, so they do not take part in the identity of a task
    body = req.model_dump()
    for o in body["outputs"]:
        o.pop("put_url", None)
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


class Task:
    def __init__(self, req: TaskRequest, cap: Capability, mode: str):
        self.req = req
        self.cap = cap
        self.mode = mode
        self.hash = _request_hash(req)
        self.status = "queued"
        self.progress = 0.0
        self.message: str | None = "waiting for the GPU"
        self.created = time.time()
        self.started: float | None = None
        self.finished: float | None = None
        self.cancel_event = threading.Event()
        self.cancel_requested = False
        self.result: RawResult | None = None
        self.artifacts: list[dict[str, Any]] = []
        self.error: dict[str, Any] | None = None
        self.timing: dict[str, float] = {}
        self.device: str | None = None
        self.handle: asyncio.Task | None = None

    def set_progress(self, fraction: float, message: str | None) -> None:
        self.progress = round(fraction, 4)
        if message:
            self.message = message

    def public(self) -> dict[str, Any]:
        r = self.result
        warnings = list(r.warnings) if r else []
        if self.mode == "mock" and MOCK_WARNING not in warnings:
            warnings.insert(0, MOCK_WARNING)
        return {
            "task_id": self.req.task_id,
            "capability": self.req.capability,
            "capability_version": self.cap.version,
            "status": self.status,
            "progress": self.progress,
            "message": self.message,
            "mode": self.mode,
            "cancel_requested": self.cancel_requested,
            "device": self.device,
            "model": (r.model if r else None) or None,
            "metrics": r.metrics if r else [],
            "artifacts": self.artifacts,
            "raw": r.raw if r else {},
            "input_stats": r.input_stats if r else {},
            "timing": {k: round(v, 3) for k, v in self.timing.items()},
            "warnings": warnings,
            "error": self.error,
            "created_at": self.created,
            "finished_at": self.finished,
        }


class TaskManager:
    def __init__(self, settings: Any, capabilities: dict[str, Capability], registry: LazyRegistry):
        self.settings = settings
        self.caps = capabilities
        self.registry = registry
        self.tasks: dict[str, Task] = {}
        self._device_locks: dict[str, asyncio.Lock] = {}
        self._running_models: dict[str, int] = {}

    # ---- submission -------------------------------------------------------------------------
    def submit(self, req: TaskRequest) -> tuple[Task, bool]:
        """Returns (task, created). Re-submitting the same task_id returns the existing task."""
        self._purge()
        existing = self.tasks.get(req.task_id)
        if existing is not None:
            if existing.hash != _request_hash(req):
                raise WorkerError("conflict", "A different task with this task_id already exists.",
                                  {"task_id": req.task_id})
            return existing, False
        cap = self.caps.get(req.capability)
        if cap is None:
            raise WorkerError("unknown_capability", f"Capability {req.capability!r} is not served by this worker.",
                              {"available": sorted(self.caps)})
        status, reason = cap.availability(self.settings.mock)
        if status not in {"implemented", "experimental", "mock"}:
            raise WorkerError("capability_unavailable", f"{req.capability} cannot run on this worker now.",
                              {"status": status, "reason": reason})
        if req.capability_version and req.capability_version.split(".")[0] != cap.version.split(".")[0]:
            raise WorkerError("conflict", "Capability major version mismatch.",
                              {"requested": req.capability_version, "served": cap.version})
        task = Task(req, cap, "mock" if self.settings.mock else "real")
        self.tasks[req.task_id] = task
        task.handle = asyncio.get_running_loop().create_task(self._run(task))
        return task, True

    def get(self, task_id: str) -> Task:
        t = self.tasks.get(task_id)
        if t is None:
            raise WorkerError("not_found", f"Task {task_id!r} is not known on this worker (it may have expired).")
        return t

    def cancel(self, task_id: str) -> Task:
        t = self.get(task_id)
        if t.status in TERMINAL:
            raise WorkerError("conflict", f"Task is already {t.status}.", {"status": t.status})
        t.cancel_requested = True
        t.cancel_event.set()
        if t.status == "queued" and t.handle is not None:
            t.handle.cancel()  # still waiting for the GPU lock: stop it now
            self._finish_cancelled(t)
        else:
            t.message = "cancelling"
        return t

    # ---- state ------------------------------------------------------------------------------
    def queue_length(self) -> int:
        return sum(1 for t in self.tasks.values() if t.status == "queued")

    def running(self) -> list[str]:
        return [t.req.task_id for t in self.tasks.values() if t.status == "running"]

    def model_busy(self, key: str) -> bool:
        return self._running_models.get(key, 0) > 0

    def _device_lock(self, device: str) -> asyncio.Lock:
        return self._device_locks.setdefault(device, asyncio.Lock())

    def _purge(self) -> None:
        cutoff = time.time() - self.settings.task_retention_s
        for tid, t in list(self.tasks.items()):
            if t.status in TERMINAL and (t.finished or 0) < cutoff:
                self.tasks.pop(tid, None)
                shutil.rmtree(self.settings.work_dir / tid, ignore_errors=True)

    def _finish_cancelled(self, t: Task) -> None:
        t.status = "cancelled"
        t.message = "cancelled by request"
        t.finished = time.time()

    # ---- execution --------------------------------------------------------------------------
    async def _run(self, t: Task) -> None:
        cap = t.cap
        deadline = t.created + t.req.deadline_s
        workdir = Path(self.settings.work_dir) / t.req.task_id
        workdir.mkdir(parents=True, exist_ok=True)
        try:
            device = "cpu" if self.settings.mock else gpu.pick(cap.gpu, cap.allow_cpu)
            t.device = device
            lock = self._device_lock(device)
            async with lock:
                t.timing["queued_s"] = time.time() - t.created
                if t.cancel_event.is_set():
                    self._finish_cancelled(t)
                    return
                if time.time() > deadline:
                    raise WorkerError("deadline_exceeded", "The deadline passed while the task was queued.")
                t.status, t.started, t.message = "running", time.time(), "starting"
                if cap.model_key:
                    self._running_models[cap.model_key] = self._running_models.get(cap.model_key, 0) + 1
                try:
                    await self._execute(t, device, deadline, workdir)
                finally:
                    if cap.model_key:
                        self._running_models[cap.model_key] -= 1
                        self.registry.touch(cap.model_key)
        except asyncio.CancelledError:
            if t.status not in TERMINAL:
                self._finish_cancelled(t)
        except Cancelled:
            self._finish_cancelled(t)
        except BaseException as exc:  # noqa: BLE001 - every failure becomes a task error, the worker lives on
            err = from_exception(exc)
            if err.code == "internal":
                log.exception("task %s failed", t.req.task_id)
            t.status, t.error, t.finished = "failed", err.body()["error"], time.time()
            t.message = err.message
            if err.code == "out_of_memory":
                gpu.free_memory()

    async def _execute(self, t: Task, device: str, deadline: float, workdir: Path) -> None:
        cap = t.cap
        model = None
        if not self.settings.mock and cap.model_key and cap.load is not None:
            t.message = "loading model"
            model, load_s = await self.registry.get(cap.model_key, cap.load, device, self.settings)
            t.timing["load_s"] = load_s
        else:
            t.timing["load_s"] = 0.0
        ctx = RunContext(
            task_id=t.req.task_id, capability=cap.id, inputs=t.req.inputs, params=t.req.params, model=model,
            device=device, workdir=workdir, settings=self.settings, cancel_event=t.cancel_event, deadline=deadline,
            _progress=t.set_progress, outputs=list(t.req.outputs),
        )
        fn = cap.mock if self.settings.mock else cap.infer
        t0 = time.perf_counter()
        loop = asyncio.get_running_loop()
        fut = loop.run_in_executor(None, fn, ctx)
        remaining = max(0.1, deadline - time.time())
        done, _ = await asyncio.wait({fut}, timeout=remaining)
        if not done:
            # the thread cannot be killed: ask it to stop, keep the GPU lock until it really has
            t.cancel_event.set()
            t.message = "deadline exceeded, stopping"
            try:
                await fut
            except BaseException:  # noqa: BLE001
                pass
            raise WorkerError("deadline_exceeded", "The task did not finish before its deadline.",
                              {"deadline_s": t.req.deadline_s})
        result: RawResult = fut.result()
        elapsed = time.perf_counter() - t0
        io_s = ctx.timing.get("io_s", 0.0)
        t.timing["io_s"] = io_s
        t.timing["infer_s"] = ctx.timing.get("infer_s", max(0.0, elapsed - io_s))
        if t.cancel_event.is_set() and t.cancel_requested:
            raise Cancelled()
        t.result = result
        t.message = "uploading outputs"
        t0 = time.perf_counter()
        t.artifacts = await asyncio.to_thread(self._upload_all, t, result)
        t.timing["io_s"] = t.timing.get("io_s", 0.0) + (time.perf_counter() - t0)
        t.progress, t.status, t.finished, t.message = 1.0, "succeeded", time.time(), "done"

    def _upload_all(self, t: Task, result: RawResult) -> list[dict[str, Any]]:
        specs = {o.name: o for o in t.req.outputs}
        out = []
        for a in result.artifacts:
            if not a.path.exists():
                continue
            spec = specs.get(a.name)
            entry = {"name": a.name, "bytes": a.path.stat().st_size, "sha256": sha256_file(a.path),
                     "content_type": (spec.content_type if spec and spec.content_type else a.content_type)}
            if spec is not None and spec.put_url:
                upload(spec.put_url, a.path, entry["content_type"])
                entry.update(key=spec.key or key_from_url(spec.put_url), uploaded=True)
            else:
                entry.update(key=f"local:{t.req.task_id}/{a.path.name}", uploaded=False)
            out.append(entry)
        missing = [n for n in specs if n not in {a.name for a in result.artifacts}]
        if missing:
            result.warnings.append(f"Requested outputs not produced by this capability: {', '.join(missing)}")
        if any(not e["uploaded"] for e in out):
            result.warnings.append("Some artifacts had no pre-signed URL and stay on the worker disk only "
                                   "(key prefix 'local:'); they are deleted when the task expires.")
        return out
