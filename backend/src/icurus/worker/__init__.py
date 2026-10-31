"""`arq icurus.worker.WorkerSettings` runs jobs when ICURUS_QUEUE=redis."""

from icurus.core.config import settings


async def run_job(ctx, job_id: str) -> None:
    from icurus.worker.runner import run_job as run

    await run(job_id)


async def run_answer(ctx, request: dict) -> dict:
    """An answer that does not run inline (ICU-BE-003 p. 36 §10.4): Mild and Deep, or Base with
    uncached data or a model worker."""
    from icurus.conversation.service import AskRequest, Deps, answer
    from icurus.llm.gateway import gateway

    res = await answer(AskRequest(**request), Deps(gateway=gateway()))
    return {"answer_id": res.answer_id, "status": res.status}


async def refresh_reference(ctx) -> dict:
    """Daily: the reference series the climate and Kp connectors read (ICU-BE-003 p. 47)."""
    from icurus.data.reference import refresh_all

    return await refresh_all()


class WorkerSettings:
    from arq import cron

    functions = (run_job, run_answer)
    cron_jobs = (cron(refresh_reference, hour=3, minute=10),)
    max_jobs = 2
    job_timeout = 1800

    from arq.connections import RedisSettings

    redis_settings = RedisSettings.from_dsn(settings().redis_url)
