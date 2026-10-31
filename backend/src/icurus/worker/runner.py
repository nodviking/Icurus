"""Runs approved Pipelines as jobs (ICU-VIS-001 §5.3).

Inline mode (default) runs jobs on a small thread pool inside the API process, so a laptop needs
nothing but Postgres. Redis mode enqueues them for `arq icurus.worker.WorkerSettings`.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import traceback
from datetime import UTC, datetime

from sqlalchemy import select

from icurus.core.config import settings
from icurus.core.events import broker
from icurus.core.notify import notify
from icurus.db.models import Job, Pipeline, Project, Region, Result
from icurus.db.session import maker
from icurus.engine.errors import Cancelled, EngineError

log = logging.getLogger("icurus.runner")
_cancel: dict[str, threading.Event] = {}
_sem: asyncio.Semaphore | None = None
_tasks: set[asyncio.Task] = set()
TERMINAL = ("complete", "failed", "cancelled")


def cancel(job_id: str) -> bool:
    ev = _cancel.get(job_id)
    if ev:
        ev.set()
        return True
    return False


async def enqueue(job_id: str) -> None:
    if settings().queue == "redis":
        from arq import create_pool
        from arq.connections import RedisSettings

        pool = await create_pool(RedisSettings.from_dsn(settings().redis_url))
        await pool.enqueue_job("run_job", job_id, _job_id=job_id)
        return
    t = asyncio.create_task(run_job(job_id))
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


async def _set(job_id: str, result_id: str | None, **changes) -> None:
    async with maker()() as db:
        job = await db.get(Job, job_id)
        if not (job.status in ("done", "failed", "cancelled") and "status" not in changes.get("job", {})):
            for k, v in changes.get("job", {}).items():
                setattr(job, k, v)
        if result_id:
            res = await db.get(Result, result_id)
            upd = changes.get("result", {})
            # progress updates arrive from another thread and may land after the run ended:
            # a terminal status is never overwritten by a progress status
            if not (res.status in TERMINAL and upd.get("status") in ("running", "checking")):
                for k, v in upd.items():
                    setattr(res, k, v)
        await db.commit()


async def run_job(job_id: str) -> None:
    global _sem
    if _sem is None:
        _sem = asyncio.Semaphore(2)
    async with maker()() as db:
        job = await db.get(Job, job_id)
        res = await db.get(Result, job.result_id)
        pl = await db.get(Pipeline, res.pipeline_id)
        region = await db.get(Region, res.region_id) if res.region_id else None
        project_id, result_id, author = job.project_id, res.id, res.author_id
        spec_dict, plan, pipeline_id = pl.spec, pl.plan, pl.id
        execution_mode = res.execution_mode or "real"
        region_d = {"id": region.id, "name": region.name, "geometry": region.geometry, "area_km2": region.area_km2} if region else None
    if region_d is None:
        await _fail(job_id, result_id, project_id, author, {"code": "region_missing", "message": "The Region of this run no longer exists."})
        return

    loop = asyncio.get_running_loop()
    cancel_ev = threading.Event()
    _cancel[job_id] = cancel_ev
    log_lines: list[dict] = []
    pending: list = []
    t0 = time.time()

    async def settle() -> None:
        """Waits for every progress write, so none can land after the final state."""
        if pending:
            await asyncio.gather(*(asyncio.wrap_future(f) for f in pending), return_exceptions=True)

    def emit(e: dict) -> None:
        e = {**e, "job": job_id, "result": result_id, "t": round(time.time() - t0, 2)}
        log_lines.append({k: v for k, v in e.items() if k != "layer"} | ({"layer": e["layer"]["title"]} if "layer" in e else {}))
        broker.publish(project_id, e)
        if e["type"] in ("step_finished", "check_finished"):
            progress = (e.get("index", 0) + 1) / max(e.get("total", 1), 1) if e["type"] == "step_finished" else None
            status = "checking" if e.get("tool", "").startswith("T-2") or e["type"] == "check_finished" else "running"
            upd = {"log": list(log_lines)}
            if progress is not None:
                upd["progress"] = progress
            pending.append(asyncio.run_coroutine_threadsafe(_set(job_id, result_id, job=upd, result={"status": status}), loop))

    async with _sem:
        await _set(job_id, result_id, job={"status": "running", "started_at": datetime.now(UTC)}, result={"status": "running"})
        broker.publish(project_id, {"type": "job_started", "job": job_id, "result": result_id})
        try:
            from icurus.engine.pipeline import PipelineSpec
            from icurus.engine.run import run_pipeline

            spec = PipelineSpec.model_validate(spec_dict)
            out = await asyncio.to_thread(
    run_pipeline,
    spec,
    region_d,
    project_id,
    result_id,
    pipeline_id,
    emit,
    cancel_ev,
    plan,
    execution_mode,
)
            await settle()
        except Cancelled:
            await settle()
            await _set(job_id, result_id, job={"status": "cancelled", "finished_at": datetime.now(UTC), "log": log_lines}, result={"status": "cancelled", "finished_at": datetime.now(UTC)})
            broker.publish(project_id, {"type": "job_cancelled", "job": job_id, "result": result_id})
            await _answer(result_id)
            return
        except EngineError as e:
            await settle()
            log_lines.append({"type": "error", **e.to_dict()})
            await _fail(job_id, result_id, project_id, author, e.to_dict(), log_lines)
            return
        except Exception as e:
            await settle()
            log.exception("job %s crashed", job_id)
            log_lines.append({"type": "error", "message": str(e), "trace": traceback.format_exc()[-2000:]})
            await _fail(job_id, result_id, project_id, author, {"code": "server_error", "message": "The run stopped because of a fault on our side.", "recovery": "Try again."}, log_lines)
            return
        finally:
            _cancel.pop(job_id, None)

    await _complete(job_id, result_id, project_id, author, out, log_lines)


async def _fail(job_id, result_id, project_id, author, err: dict, log_lines=None) -> None:
    now = datetime.now(UTC)
    await _set(job_id, result_id, job={"status": "failed", "finished_at": now, **({"log": log_lines} if log_lines else {})}, result={"status": "failed", "error": err, "finished_at": now})
    async with maker()() as db:
        if author:
            await notify(db, author, "run_failed", f"Your run failed: {err.get('message')}", f"/projects/{project_id}?drawer=log&sel=result:{result_id}", project_id)
        await db.commit()
    broker.publish(project_id, {"type": "job_failed", "job": job_id, "result": result_id, "error": err})
    await _answer(result_id)


async def _answer(result_id: str) -> None:
    """Runs started from a Thread are answered (or their failure explained) in that Thread."""
    from icurus.orchestrator.service import on_result

    try:
        await on_result(result_id)
    except Exception:
        log.exception("could not answer in the Thread for %s", result_id)


async def _complete(job_id, result_id, project_id, author, out: dict, log_lines: list) -> None:
    from icurus.db.models import Layer

    now = datetime.now(UTC)
    async with maker()() as db:
        res = await db.get(Result, result_id)
        res.values, res.checks, res.grade, res.reasons = out["values"], out["checks"], out["grade"], out["reasons"]
        res.evidence, res.outputs, res.execution = out["evidence"], out["outputs"], out["execution"]
        res.status, res.finished_at = "complete", now
        job = await db.get(Job, job_id)
        job.status, job.finished_at, job.progress, job.log = "done", now, 1.0, log_lines
        pl = await db.get(Pipeline, res.pipeline_id)
        pl.status = "executed"
        proj = await db.get(Project, project_id)
        proj.last_activity = now
        n = (await db.scalars(select(Layer.order).where(Layer.project_id == project_id).order_by(Layer.order.desc()).limit(1))).first() or 0
        for i, lay in enumerate(out["outputs"]["layers"]):
            db.add(Layer(project_id=project_id, name=f"{lay['title']} · {res.title}, v{res.version}", kind=lay["kind"], source=f"result:{result_id}", object_key=lay["key"], style=lay["style"], time=lay.get("date"), order=n + i + 1))
        if author:
            await notify(db, author, "run_finished", f"{res.title}, v{res.version} is ready · grade {res.grade}", f"/projects/{project_id}?left=results&sel=result:{result_id}", project_id)
        await db.commit()
    broker.publish(project_id, {"type": "job_finished", "job": job_id, "result": result_id, "grade": out["grade"]})
    await _answer(result_id)
