"""The exchange bucket model workers upload their outputs to, and the limits that keep it free.

Workers on Kaggle cannot reach the backend's own store, so the backend hands each task pre-signed
PUT URLs into an S3-compatible bucket (Cloudflare R2 by default; Q-7, spec p. 25 and p. 38). R2 has
no spending cap of its own, so this module is the cap. Every URL issued is a row in
``exchange_objects`` and the limits are read from those rows:

* storage: what is stored now stays under ``exchange_max_total_gb``
* per object: anything over ``exchange_max_object_mb`` is deleted once measured
* per day: at most ``exchange_daily_uploads`` URLs and ``exchange_daily_gb`` uploaded
* per month: Class A (one PUT per URL) and Class B (one HEAD per measurement) stay under
  ``exchange_month_class_a`` and ``exchange_month_class_b``
* retention: every object is deleted ``exchange_retention_h`` hours after its URL was issued

A pre-signed PUT cannot limit how much is sent, so until an object is measured it is counted at the
per-object maximum. When a limit would be crossed no URL is issued: the worker still runs the task
and keeps the outputs on its own disk, and the answer says why.

A budget alert (for example $1) is set in the Cloudflare dashboard (Billing → Billable usage →
Budget alerts); no API key here can set one.
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text

from icurus.core.config import Settings, settings
from icurus.db.models import ExchangeObject
from icurus.db.session import maker

log = logging.getLogger("icurus.exchange")

GB = 1024**3
MB = 1024**2
# one constant key for pg_advisory_xact_lock: concurrent tasks check and reserve one at a time
_LOCK = 0x1C0E_C4A6
_NAME = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")
SURYA_CHANNELS_OUT = ["aia94", "aia171", "aia193", "aia304", "hmi_m"]

# Which artifacts each capability writes (icurus_workers/*/): only those get a URL, so no Class A
# operation is spent on a file that will never exist. surya's prediction_nc is never requested: it
# is large, and asking for it is what makes the worker keep it.
_ARTIFACTS: dict[str, list[str]] = {
    "model.prithvi.flood_segmentation": ["mask", "probability"],
    "model.prithvi.burn_scar_segmentation": ["mask", "probability"],
    "model.lunarfm.mare_patch_segmentation": ["mask", "probability"],
    "model.lunarfm.ice_prospectivity": ["prospectivity"],
    "model.zoobot.embedding": ["embedding"],
}

_client: Any = None


def output_names(capability: str, params: dict[str, Any] | None = None) -> list[str]:
    if capability == "model.surya.forecast_1h":
        chans = (params or {}).get("channels_out") or SURYA_CHANNELS_OUT
        names = [f"forecast_{c}" for c in chans if isinstance(c, str)]
    else:
        names = list(_ARTIFACTS.get(capability, []))
    return [n for n in dict.fromkeys(names) if _NAME.match(n)]


def client() -> Any:
    global _client
    if _client is None:
        import boto3
        from botocore.config import Config

        s = settings()
        _client = boto3.client(
            "s3",
            endpoint_url=s.exchange_endpoint,
            aws_access_key_id=s.exchange_access_key,
            aws_secret_access_key=s.exchange_secret_key,
            region_name="auto",
            config=Config(signature_version="s3v4", retries={"max_attempts": 3}),
        )
    return _client


@dataclass
class Usage:
    stored_bytes: int  # objects not deleted; unmeasured ones at the per-object maximum
    today_uploads: int
    today_bytes: int  # uploaded today, deleted or not; unmeasured at the per-object maximum
    month_class_a: int
    month_class_b: int


def _day_start(now: datetime) -> datetime:
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def _month_start(now: datetime) -> datetime:
    return _day_start(now).replace(day=1)


async def usage(db, s: Settings | None = None, now: datetime | None = None) -> Usage:
    s = s or settings()
    now = now or datetime.now(UTC)
    worst = s.exchange_max_object_mb * MB
    size = func.coalesce(ExchangeObject.bytes, worst)
    day, month = _day_start(now), _month_start(now)
    stored = await db.scalar(select(func.coalesce(func.sum(size), 0)).where(ExchangeObject.deleted_at.is_(None)))
    today_n, today_b = (await db.execute(select(func.count(), func.coalesce(func.sum(size), 0)).where(ExchangeObject.issued_at >= day))).one()
    month_a = await db.scalar(select(func.count()).where(ExchangeObject.issued_at >= month))
    month_b = await db.scalar(select(func.count()).where(ExchangeObject.measured_at >= month))
    return Usage(int(stored), int(today_n), int(today_b), int(month_a), int(month_b))


def refusal(u: Usage, n: int, s: Settings) -> str | None:
    """Why n more URLs cannot be issued, or None when every limit has room."""
    worst = n * s.exchange_max_object_mb * MB
    if u.stored_bytes + worst > s.exchange_max_total_gb * GB:
        return f"the exchange bucket is near its {s.exchange_max_total_gb:g} GB storage limit"
    if u.today_uploads + n > s.exchange_daily_uploads:
        return f"today's limit of {s.exchange_daily_uploads} worker uploads is reached"
    if u.today_bytes + worst > s.exchange_daily_gb * GB:
        return f"today's limit of {s.exchange_daily_gb:g} GB of worker uploads is reached"
    if u.month_class_a + n > s.exchange_month_class_a:
        return f"this month's limit of {s.exchange_month_class_a:,} upload operations is reached"
    if u.month_class_b + n > s.exchange_month_class_b:
        return f"this month's limit of {s.exchange_month_class_b:,} read operations is reached"
    return None


def _warn_near(u: Usage, s: Settings) -> None:
    for what, used, limit in (
        ("storage bytes", u.stored_bytes, s.exchange_max_total_gb * GB),
        ("uploads today", u.today_uploads, s.exchange_daily_uploads),
        ("bytes today", u.today_bytes, s.exchange_daily_gb * GB),
        ("Class A operations this month", u.month_class_a, s.exchange_month_class_a),
        ("Class B operations this month", u.month_class_b, s.exchange_month_class_b),
    ):
        if limit and used >= s.exchange_quota_warn * limit:
            log.warning("exchange bucket: %s at %.0f%% of the limit (%d of %d)", what, 100 * used / limit, used, limit)


def _key(worker: str, task_id: str, name: str, now: datetime) -> str:
    return f"workers/{worker}/{now:%Y-%m-%d}/{task_id}/{name}"


async def issue(worker: str, task_id: str, capability: str, params: dict[str, Any] | None = None) -> tuple[list[dict[str, Any]], str | None]:
    """OutputSpecs with pre-signed PUT URLs for the task, and the reason when none could be issued
    because of a limit. Returns ([], None) when the bucket is not configured or the capability
    writes no files."""
    s = settings()
    names = output_names(capability, params)
    if not s.exchange_configured() or not names:
        return [], None
    now = datetime.now(UTC)
    async with maker()() as db:
        await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK})
        u = await usage(db, s, now)
        if why := refusal(u, len(names), s):
            log.warning("exchange bucket: no upload URLs for %s (%s): %s", task_id, capability, why)
            return [], why
        specs = []
        for name in names:
            key = _key(worker, task_id, name, now)
            url = await asyncio.to_thread(
                client().generate_presigned_url, "put_object", Params={"Bucket": s.exchange_bucket, "Key": key}, ExpiresIn=s.exchange_put_ttl_s
            )
            db.add(ExchangeObject(key=key, worker=worker, task_id=task_id, name=name, issued_at=now))
            specs.append({"name": name, "put_url": url, "key": key})
        await db.commit()
    u.today_uploads += len(names)
    u.month_class_a += len(names)
    _warn_near(u, s)
    return specs, None


def _missing(exc: Exception) -> bool:
    code = str(((getattr(exc, "response", None) or {}).get("Error") or {}).get("Code", ""))
    return code in ("404", "NoSuchKey", "NotFound")


async def _delete(key: str) -> None:
    try:
        await asyncio.to_thread(client().delete_object, Bucket=settings().exchange_bucket, Key=key)
    except Exception as exc:
        if not _missing(exc):
            raise


async def settle(task_id: str, artifacts: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """Measure what the task really uploaded, delete anything over the per-object limit, and return
    the artifacts with deleted ones marked not uploaded, plus warnings for the answer."""
    s = settings()
    if not s.exchange_configured():
        return artifacts, []
    limit = s.exchange_max_object_mb * MB
    removed: set[str] = set()
    warnings: list[str] = []
    async with maker()() as db:
        rows = (await db.scalars(select(ExchangeObject).where(ExchangeObject.task_id == task_id, ExchangeObject.measured_at.is_(None)))).all()
        for row in rows:
            try:
                head = await asyncio.to_thread(client().head_object, Bucket=s.exchange_bucket, Key=row.key)
                size = int(head.get("ContentLength") or 0)
            except Exception as exc:  # noqa: BLE001 - one unreachable object must not fail the task
                if not _missing(exc):
                    # unmeasured: it stays counted at the maximum and the cleanup removes it
                    log.warning("exchange bucket: could not measure %s: %s", row.key, exc)
                    continue
                size = 0
            row.bytes, row.measured_at = size, datetime.now(UTC)
            if size > limit:
                try:
                    await _delete(row.key)
                except Exception as exc:  # noqa: BLE001 - left for the cleanup to retry
                    log.warning("exchange bucket: could not delete oversized %s: %s", row.key, exc)
                    continue
                row.deleted_at, row.deleted_reason = datetime.now(UTC), "too_large"
                removed.add(row.key)
                warnings.append(f"Output {row.name} was {size / MB:.0f} MB, over the {s.exchange_max_object_mb} MB limit, and was deleted.")
                log.warning("exchange bucket: deleted %s (%d bytes, limit %d)", row.key, size, limit)
        await db.commit()
    out = [{**a, "uploaded": False} if isinstance(a, dict) and a.get("key") in removed else a for a in artifacts]
    return out, warnings


async def cleanup(now: datetime | None = None) -> int:
    """Delete objects older than the retention period. Returns how many were removed."""
    s = settings()
    if not s.exchange_configured():
        return 0
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(hours=s.exchange_retention_h)
    done = 0
    async with maker()() as db:
        rows = (await db.scalars(select(ExchangeObject).where(ExchangeObject.deleted_at.is_(None), ExchangeObject.issued_at < cutoff).limit(1000))).all()
        for row in rows:
            try:
                await _delete(row.key)
            except Exception as exc:  # noqa: BLE001 - retried on the next pass
                log.warning("exchange bucket: could not delete %s: %s", row.key, exc)
                continue
            row.deleted_at, row.deleted_reason = now, "expired"
            done += 1
        await db.commit()
    if done:
        log.info("exchange bucket: deleted %d expired objects", done)
    return done


async def cleanup_loop() -> None:
    while True:
        try:
            await cleanup()
        except Exception:
            log.warning("exchange bucket cleanup failed", exc_info=True)
        await asyncio.sleep(settings().exchange_cleanup_interval_s)


async def status(db) -> dict[str, Any]:
    """Usage against every limit, for /admin/exchange."""
    s = settings()
    u = await usage(db, s)
    return {
        "configured": s.exchange_configured(),
        "usage": asdict(u),
        "limits": {
            "max_object_bytes": s.exchange_max_object_mb * MB,
            "max_total_bytes": int(s.exchange_max_total_gb * GB),
            "daily_uploads": s.exchange_daily_uploads,
            "daily_bytes": int(s.exchange_daily_gb * GB),
            "month_class_a": s.exchange_month_class_a,
            "month_class_b": s.exchange_month_class_b,
            "retention_h": s.exchange_retention_h,
        },
    }
