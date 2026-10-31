"""Daily answer quotas by mode (Q-2, spec p. 61 §22.1): 40 Base, 15 Mild, 3 Deep per user per day
by default, a second limit beside the compute units of land runs."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from icurus.core.config import settings
from icurus.core.errors import ApiError
from icurus.db.models import Answer


def day_start(now: datetime | None = None) -> datetime:
    n = now or datetime.now(UTC)
    return n.replace(hour=0, minute=0, second=0, microsecond=0)


async def used_today(db: AsyncSession, user_id: str, now: datetime | None = None) -> dict[str, int]:
    rows = (await db.execute(select(Answer.mode, func.count()).where(Answer.created_by == user_id, Answer.created_at >= day_start(now), Answer.parent_id.is_(None)).group_by(Answer.mode))).all()
    used = {m: 0 for m in ("base", "mild", "deep")}
    used.update({m: n for m, n in rows})
    return used


async def remaining(db: AsyncSession, user_id: str, now: datetime | None = None) -> dict[str, int]:
    used = await used_today(db, user_id, now)
    limits = settings().mode_daily_quota
    return {m: max(0, limits.get(m, 0) - used[m]) for m in ("base", "mild", "deep")}


async def check(db: AsyncSession, user_id: str, mode: str, now: datetime | None = None) -> None:
    left = await remaining(db, user_id, now)
    if left[mode] <= 0:
        limit = settings().mode_daily_quota.get(mode, 0)
        raise ApiError(429, "quota_exceeded", f"You have used today's {limit} {mode.title()} answers. The count resets at midnight UTC.", {"mode": mode, "remaining": left})
