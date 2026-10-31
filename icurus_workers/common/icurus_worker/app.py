"""The FastAPI application every worker serves. Only /v1/* exists: no docs, no file browser."""

from __future__ import annotations

import asyncio
import logging
import platform
import time
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import PROTOCOL_VERSION, __version__, gpu
from .auth import SIG_HEADER, TS_HEADER, verify
from .capabilities import Capability
from .errors import WorkerError
from .models import LazyRegistry
from .protocol import TaskRequest
from .settings import Settings
from .tasks import TaskManager

log = logging.getLogger("icurus_worker")


class WorkerRuntime:
    """Everything one worker process holds: settings, capabilities, models, tasks and self-test results."""

    def __init__(self, settings: Settings, capabilities: list[Capability]):
        self.settings = settings
        self.caps = {c.id: c for c in capabilities}
        self.registry = LazyRegistry(settings.idle_unload_s)
        self.tasks = TaskManager(settings, self.caps, self.registry)
        self.self_test: dict[str, Any] = {"state": "not_run", "results": {}}
        self.started = time.time()

    def health(self) -> dict[str, Any]:
        running = self.tasks.running()
        results = self.self_test.get("results", {})
        failed = [k for k, v in results.items() if v.get("passed") is False]
        runnable = [c for c in self.caps.values() if c.availability(self.settings.mock)[0]
                    in {"implemented", "experimental", "mock"}]
        state = "busy" if running else "ready"
        if failed or not runnable:
            state = "degraded" if not running else "busy"
        return {
            "worker": self.settings.worker,
            "state": state,
            "mode": self.settings.model_mode,
            "worker_version": __version__,
            "protocol_version": PROTOCOL_VERSION,
            "uptime_s": round(time.time() - self.started),
            "loaded_models": self.registry.state(),
            "gpus": gpu.devices(),
            "queue_length": self.tasks.queue_length(),
            "running_tasks": running,
            "capabilities_runnable": sorted(c.id for c in runnable),
            "self_test": self.self_test,
            "python": platform.python_version(),
        }


def create_app(runtime: WorkerRuntime) -> FastAPI:
    s = runtime.settings
    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        runtime.registry.start_reaper(runtime.tasks.model_busy)
        yield

    app = FastAPI(title=f"ICURUS worker {s.worker}", docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=lifespan)
    app.state.runtime = runtime

    @app.exception_handler(WorkerError)
    async def _worker_error(_: Request, exc: WorkerError):
        return JSONResponse(exc.body(), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        detail = [{"loc": list(e.get("loc", [])), "msg": e.get("msg")} for e in exc.errors()]
        return JSONResponse(WorkerError("invalid_input", "The request body is not a valid task.", detail).body(), 422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        code = "not_found" if exc.status_code == 404 else "invalid_input" if exc.status_code < 500 else "internal"
        return JSONResponse(WorkerError(code, str(exc.detail)).body(), status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):  # pragma: no cover
        log.exception("unhandled error")
        return JSONResponse(WorkerError("internal", "Unexpected worker error.").body(), status_code=500)

    @app.middleware("http")
    async def _auth(request: Request, call_next):
        if not request.url.path.startswith("/v1/"):
            return JSONResponse(WorkerError("not_found", "Only /v1 endpoints are served.").body(), 404)
        body = await request.body()
        path = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        try:
            verify(token=s.token, secret=s.signing_secret, authorization=request.headers.get("authorization"),
                   timestamp=request.headers.get(TS_HEADER), signature=request.headers.get(SIG_HEADER),
                   method=request.method, path=path, body=body, max_skew_s=s.max_clock_skew_s)
        except WorkerError as exc:
            return JSONResponse(exc.body(), status_code=exc.status)
        return await call_next(request)

    @app.get("/v1/health")
    async def health():
        return runtime.health()

    @app.get("/v1/capabilities")
    async def capabilities():
        return {"worker": s.worker, "mode": s.model_mode,
                "capabilities": [c.public(s.mock, s.worker) for c in runtime.caps.values()]}

    @app.post("/v1/tasks", status_code=202)
    async def submit(req: TaskRequest):
        task, created = runtime.tasks.submit(req)
        await asyncio.sleep(0)  # let the task start so the first status is meaningful
        return JSONResponse(task.public(), status_code=202 if created else 200)

    @app.get("/v1/tasks/{task_id}")
    async def status(task_id: str):
        return runtime.tasks.get(task_id).public()

    @app.post("/v1/tasks/{task_id}/cancel")
    async def cancel(task_id: str):
        return runtime.tasks.cancel(task_id).public()

    @app.post("/v1/models/{model_id}/unload")
    async def unload(model_id: str):
        known = {c.model_key for c in runtime.caps.values() if c.model_key}
        if model_id not in known:
            raise WorkerError("not_found", f"Model {model_id!r} is not served by this worker.", {"models": sorted(known)})
        if runtime.tasks.model_busy(model_id):
            raise WorkerError("conflict", "The model is in use by a running task; cancel it or wait.")
        freed = await runtime.registry.unload(model_id) if model_id in {m["id"] for m in runtime.registry.state()} \
            else False
        return {"model": model_id, "unloaded": freed, "gpus": gpu.devices()}

    return app
