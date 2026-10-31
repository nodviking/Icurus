"""Passwords (argon2id), sessions and one-time tokens."""

from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from icurus.core.config import settings
from icurus.core.ids import digest, token
from icurus.db.models import EmailToken, Session, User

_ph = PasswordHasher()
# a fixed hash to verify against when the email is unknown, so timing does not reveal accounts
_DUMMY = _ph.hash("not-a-real-password")


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def check_password(user: User | None, pw: str) -> bool:
    try:
        return _ph.verify(user.password_hash if user and user.password_hash else _DUMMY, pw) and bool(user and user.password_hash)
    except (VerificationError, InvalidHashError):
        return False


async def create_session(db: AsyncSession, user: User, client: str = "web", user_agent: str | None = None) -> str:
    raw = token()
    db.add(Session(id=digest(raw), user_id=user.id, client=client, user_agent=(user_agent or "")[:300], expires_at=datetime.now(UTC) + timedelta(days=settings().session_days)))
    return raw


async def session_user(db: AsyncSession, raw: str | None) -> User | None:
    if not raw:
        return None
    s = await db.get(Session, digest(raw))
    if not s or s.expires_at < datetime.now(UTC) or s.user.deleted_at:
        return None
    now = datetime.now(UTC)
    if not s.last_active or (now - s.last_active).total_seconds() > 300:
        s.last_active = now
        await db.commit()
    return s.user


async def issue_token(db: AsyncSession, user: User, purpose: str, minutes: int, next: str | None = None) -> str:
    raw = token()
    db.add(EmailToken(id=digest(raw), user_id=user.id, purpose=purpose, next=next, expires_at=datetime.now(UTC) + timedelta(minutes=minutes)))
    return raw


async def use_token(db: AsyncSession, raw: str, purpose: str) -> EmailToken | None:
    """Returns the token if valid and marks it used (single use); None if unknown, used or expired."""
    t = await db.get(EmailToken, digest(raw))
    if not t or t.purpose != purpose or t.used_at or t.expires_at < datetime.now(UTC):
        return None
    t.used_at = datetime.now(UTC)
    return t


async def revoke_sessions(db: AsyncSession, user_id: str, keep: str | None = None) -> None:
    rows = (await db.scalars(select(Session).where(Session.user_id == user_id))).all()
    for s in rows:
        if s.id != (digest(keep) if keep else None):
            await db.delete(s)
