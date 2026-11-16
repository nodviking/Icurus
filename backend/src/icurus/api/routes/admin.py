"""Deployment owners only (ICU-BE-003 p. 57 Table 35; G-5: ICURUS_ADMIN_EMAILS)."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select

from icurus.api.deps import AsAdmin, Db
from icurus.core.config import settings
from icurus.core.errors import not_found
from icurus.db.models import Worker

router = APIRouter(prefix="/admin", tags=["admin"])


def worker_out(w: Worker) -> dict:
    return {"id": w.id, "name": w.name, "configured": bool(settings().worker_urls().get(w.id)), "state": w.state, "requests_month": w.requests_month, "request_limit": settings().worker_month_requests, "last_health": w.last_health, "last_error": w.last_error}


@router.get("/workers")
async def workers(admin: AsAdmin, db: Db):
    return [worker_out(w) for w in (await db.scalars(select(Worker).order_by(Worker.id))).all()]


@router.post("/workers/{wid}/check")
async def check_worker(wid: str, admin: AsAdmin, db: Db):
    from icurus.workers.health import check

    if wid not in ("terra", "helios", "cosmos"):
        raise not_found("This worker")
    await check(wid, force=True)
    db.expire_all()
    return worker_out(await db.get(Worker, wid))


@router.get("/exchange")
async def exchange_usage(admin: AsAdmin, db: Db):
    """The worker exchange bucket's usage against its storage, daily and monthly limits."""
    from icurus.execution.exchange import status

    return await status(db)


@router.get("/llm/budget")
async def llm_budget(admin: AsAdmin):
    from icurus.llm.gateway import scheduler

    s = settings()
    return {**await scheduler().snapshot(s.llm_model), "mode_tokens_max": s.mode_tokens_max, "mode_daily_quota": s.mode_daily_quota}
