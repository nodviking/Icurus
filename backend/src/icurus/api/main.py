"""The ICURUS API: the only component the browser talks to apart from the tile server."""

import logging
import secrets
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from icurus.api.routes import (
    admin,
    answers,
    auth,
    capabilities,
    catalogue,
    comments,
    data,
    events,
    invitations,
    me,
    paper,
    project_settings,
    projects,
    public,
    recent,
    regions,
    science,
    share,
    targets,
    threads,
    tiles,
    tools,
)
from icurus.core.config import settings
from icurus.core.errors import ApiError
from icurus.core.trace import trace_id

log = logging.getLogger("icurus.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    import asyncio

    # the raster stack is imported once here: lazy imports from several tile threads at once race
    # on the half-initialised rio_tiler.io module and fail with an ImportError
    import rasterio  # noqa: F401
    import rio_tiler.colormap
    import rio_tiler.errors
    import rio_tiler.io
    import rio_tiler.models  # noqa: F401

    from icurus.core.events import broker

    broker.bind(asyncio.get_running_loop())
    relay = asyncio.create_task(broker.redis_relay()) if settings().queue == "redis" else None
    await _recover_jobs()
    await _recover_answers()
    await _sync_capabilities()
    cleanup = None
    if settings().exchange_configured():
        from icurus.execution.exchange import cleanup_loop

        cleanup = asyncio.create_task(cleanup_loop())
    yield
    for t in (relay, cleanup):
        if t:
            t.cancel()


async def _sync_capabilities() -> None:
    """Mirrors the code registry into the capabilities table for the UI (ICU-BE-003 p. 29)."""
    from icurus.capabilities.registry import registry
    from icurus.db.session import maker

    try:
        async with maker()() as db:
            await registry().sync(db)
    except Exception:
        logging.getLogger("icurus").warning("capabilities not synced to the database", exc_info=True)


async def _recover_jobs() -> None:
    """Inline jobs do not survive a restart: mark them failed, with the reason, so nothing hangs."""
    if settings().queue != "inline":
        return
    from sqlalchemy import update

    from icurus.db.models import Job, Result
    from icurus.db.session import maker

    try:
        async with maker()() as db:
            err = {"code": "worker_unavailable", "message": "The run stopped because the server restarted.", "recovery": "Run it again."}
            await db.execute(update(Result).where(Result.status.in_(["queued", "running", "checking"])).values(status="failed", error=err))
            await db.execute(update(Job).where(Job.status.in_(["queued", "running"])).values(status="failed"))
            await db.commit()
    except Exception:
        log.warning("could not recover jobs", exc_info=True)


async def _recover_answers() -> None:
    """Answers run in the API process. One that was mid-run when the process stopped would otherwise
    spin for ever: it is marked failed with the reason, and the reader can try it again."""
    if settings().queue != "inline":
        return
    from sqlalchemy import select

    from icurus.db.models import Answer, Message, Thread
    from icurus.db.session import maker
    from icurus.orchestrator.service import add_message

    reason = "This answer stopped because the server restarted. Nothing was lost. You can try again."
    try:
        async with maker()() as db:
            rows = (await db.scalars(select(Answer).where(Answer.status.in_(["queued", "understanding", "planning", "running", "composing"]), Answer.deleted_at.is_(None)))).all()
            for a in rows:
                a.status, a.headline, a.error = "failed", reason, {"code": "server_restarted", "detail": f"was {a.status} at startup"}
                a.document = {**(a.document or {}), "answer_id": a.id, "mode": a.mode, "status": "failed", "headline": reason, "blocks": [], "trust": None}
                reply_id = ((a.document or {}).get("request") or {}).get("reply_message_id")
                reply = await db.get(Message, reply_id) if reply_id else None
                if reply is not None:
                    reply.kind, reply.text, reply.data = "answer", reason, {"answer_id": a.id, "mode": a.mode, "status": "failed"}
                else:
                    await add_message(db, await db.get(Thread, a.thread_id), "assistant", "answer", reason, {"answer_id": a.id, "mode": a.mode, "status": "failed"})
            await db.commit()
    except Exception:
        log.warning("could not recover answers", exc_info=True)


def _logging() -> None:
    root = logging.getLogger("icurus")
    if not root.handlers:
        h = logging.StreamHandler()
        h.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
        root.addHandler(h)
        root.setLevel(logging.INFO)


def create_app() -> FastAPI:
    _logging()
    app = FastAPI(title="ICURUS API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=settings().cors_origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"], expose_headers=["x-trace-id"])

    @app.middleware("http")
    async def trace(request: Request, call_next):
        tid = request.headers.get("x-trace-id") or secrets.token_hex(8)
        trace_id.set(tid)
        response = await call_next(request)
        response.headers["x-trace-id"] = tid
        return response

    def err(status: int, code: str, message: str, detail=None) -> JSONResponse:
        return JSONResponse({"error": {"code": code, "message": message, "detail": detail}}, status, headers={"x-trace-id": trace_id.get() or ""})

    @app.exception_handler(ApiError)
    async def api_error(_: Request, e: ApiError):
        return err(e.status, e.code, e.message, e.detail)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, e: RequestValidationError):
        return err(422, "invalid", "Some fields are not valid.", [{"field": ".".join(str(x) for x in d["loc"][1:]), "message": d["msg"]} for d in e.errors()])

    @app.exception_handler(Exception)
    async def crash(_: Request, e: Exception):
        log.exception("unhandled error")
        return err(500, "server_error", "Something went wrong on our side. Your work is saved.")

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    if settings().env == "dev":

        @app.get("/dev/outbox")
        async def outbox():
            """Development only: the last emails sent, for working without a mail catcher."""
            from icurus.core import mail

            return [{"to": m["To"], "subject": m["Subject"], "body": m.get_content()} for m in reversed(mail.outbox)]

    for r in (auth.router, me.router, projects.router, invitations.router, regions.router, science.router, threads.router, share.router, paper.router, comments.router, data.router, tools.router, catalogue.router, project_settings.router, public.router, tiles.router, events.router, capabilities.router, answers.router, recent.router, targets.router, admin.router):
        app.include_router(r)
    return app


app = create_app()


def run() -> None:
    uvicorn.run("icurus.api.main:app", host="127.0.0.1", port=8000, reload=settings().env == "dev", h11_max_incomplete_event_size=131072)
