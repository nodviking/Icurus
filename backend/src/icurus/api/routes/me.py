"""The signed-in person: profile, account and sign-in, notifications and their preferences, usage
(AC-02, AC-03)."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update

from icurus.api.deps import COOKIE, CurrentUser, Db, raw_session
from icurus.api.schemas import ProfileIn, UserOut
from icurus.core.audit import audit
from icurus.core.errors import ApiError, not_found
from icurus.core.ids import digest
from icurus.core.notify import EVENTS, TABS, pref
from icurus.core.security import check_password, hash_password, revoke_sessions
from icurus.db.models import Membership, Notification, Pipeline, Project, Result, Role, Session

router = APIRouter(prefix="/me", tags=["me"])


def me_out(user) -> dict:
    return {**UserOut.of(user).model_dump(), "affiliation": user.affiliation, "role": user.profile_role, "themes": user.themes or [], "google": bool(user.google_sub), "password": bool(user.password_hash), "password_set_at": user.password_set_at}


@router.get("")
async def me(user: CurrentUser):
    return me_out(user)


class ProfileFull(ProfileIn):
    affiliation: str | None = Field(default=None, max_length=200)


@router.patch("/profile")
async def profile(body: ProfileFull, user: CurrentUser, db: Db):
    if body.name is not None:
        user.name = body.name.strip()
    if body.role is not None:
        user.profile_role = body.role
    if body.themes is not None:
        user.themes = body.themes
    if body.affiliation is not None:
        user.affiliation = body.affiliation.strip() or None
    await db.commit()
    return me_out(user)


@router.get("/recent-results")
async def recent_results(user: CurrentUser, db: Db):
    rows = (await db.scalars(select(Result).join(Membership, Membership.project_id == Result.project_id).where(Membership.user_id == user.id, Result.status == "complete", Result.deleted_at.is_(None)).order_by(Result.created_at.desc()).limit(4))).all()
    out = []
    for r in rows:
        dates = sorted({d.get("date", "")[:4] for d in (r.evidence or {}).get("data", []) if not d.get("role") and d.get("date")})
        sensor = next((d.get("collection_title") for d in (r.evidence or {}).get("data", []) if not d.get("role")), "")
        out.append({"id": r.id, "project_id": r.project_id, "title": r.title, "version": r.version, "sensor": (sensor or "").replace(" Level-2A", ""), "period": f"{dates[0]} to {dates[-1]}" if len(dates) > 1 else "", "grade": r.grade})
    return out


# ---------- notifications (AC-02) ----------


def note_out(n: Notification) -> dict:
    return {"id": n.id, "kind": n.kind, "text": n.text + (f" ({n.count})" if n.count > 1 else ""), "link": n.link, "project_id": n.project_id, "created_at": n.created_at, "read": n.read_at is not None}


@router.get("/notifications")
async def notifications(user: CurrentUser, db: Db, tab: str = "all", limit: int = 50):
    q = select(Notification).where(Notification.user_id == user.id)
    if tab in TABS:
        q = q.where(Notification.kind.in_(TABS[tab]))
    rows = (await db.scalars(q.order_by(Notification.created_at.desc()).limit(min(limit, 200)))).all()
    unread = await db.scalar(select(func.count()).select_from(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None)))
    return {"items": [note_out(n) for n in rows], "unread": unread}


class ReadIn(BaseModel):
    ids: list[int] | None = None


@router.post("/notifications/read", status_code=204)
async def mark_read(body: ReadIn, user: CurrentUser, db: Db):
    q = update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    if body.ids is not None:
        q = q.where(Notification.id.in_(body.ids))
    await db.execute(q.values(read_at=datetime.now(UTC)))
    await db.commit()


@router.get("/notification-prefs")
async def get_prefs(user: CurrentUser):
    return [{"kind": k, "label": label, "app": pref(user, k, "app"), "email": pref(user, k, "email"), "app_fixed": fixed} for k, (label, _a, _e, fixed) in EVENTS.items()]


class PrefIn(BaseModel):
    kind: str
    channel: str = Field(pattern="^(app|email)$")
    on: bool


@router.put("/notification-prefs")
async def set_pref(body: PrefIn, user: CurrentUser, db: Db):
    if body.kind not in EVENTS:
        raise not_found("This event")
    if body.channel == "app" and EVENTS[body.kind][3]:
        raise ApiError(409, "fixed", "In-app notifications for this event cannot be turned off.")
    user.prefs = {**(user.prefs or {}), f"{body.kind}.{body.channel}": body.on}
    await db.commit()
    return {"kind": body.kind, "channel": body.channel, "on": body.on}


# ---------- account and sign-in (AC-03.b) ----------


@router.get("/sessions")
async def sessions(request: Request, user: CurrentUser, db: Db):
    me_ = digest(raw_session(request) or "")
    rows = (await db.scalars(select(Session).where(Session.user_id == user.id).order_by(Session.created_at.desc()))).all()
    return [{"id": s.id[:12], "client": s.client, "device": _device(s.user_agent or ""), "created_at": s.created_at, "last_active": s.last_active or s.created_at, "current": s.id == me_} for s in rows]


def _device(ua: str) -> str:
    os_ = next((n for k, n in (("Mac OS X", "macOS"), ("Windows", "Windows"), ("Android", "Android"), ("iPhone", "iPhone"), ("Linux", "Linux")) if k in ua), "Unknown system")
    br = next((n for k, n in (("Edg/", "Edge"), ("Chrome/", "Chrome"), ("Firefox/", "Firefox"), ("Safari/", "Safari"), ("Tauri", "ICURUS desktop")) if k in ua), "Browser")
    return f"{br} on {os_}"


@router.delete("/sessions/{sid}", status_code=204)
async def end_session(sid: str, user: CurrentUser, db: Db):
    s = await db.scalar(select(Session).where(Session.user_id == user.id, Session.id.startswith(sid)))
    if s:
        await db.delete(s)
        await db.commit()


@router.post("/sessions/sign-out-others", status_code=204)
async def sign_out_others(request: Request, user: CurrentUser, db: Db):
    await revoke_sessions(db, user.id, keep=raw_session(request))
    audit(db, "account.signed_out_others", actor=user.id)
    await db.commit()


class PasswordIn(BaseModel):
    current: str | None = None
    new: str = Field(min_length=10, max_length=200)


@router.post("/password", status_code=204)
async def change_password(body: PasswordIn, request: Request, user: CurrentUser, db: Db):
    if user.password_hash and not check_password(user, body.current or ""):
        raise ApiError(401, "bad_credentials", "The current password is not right.")
    user.password_hash = hash_password(body.new)
    user.password_set_at = datetime.now(UTC)
    await revoke_sessions(db, user.id, keep=raw_session(request))
    audit(db, "account.password_changed", actor=user.id)
    await db.commit()


@router.post("/google/disconnect", status_code=204)
async def disconnect_google(user: CurrentUser, db: Db):
    """The last remaining sign-in method cannot be disconnected (AC-03.b)."""
    if not user.password_hash:
        raise ApiError(409, "last_method", "Set a password first: Google is your only way to sign in.")
    user.google_sub = None
    await db.commit()


@router.get("/delete-check")
async def delete_check(user: CurrentUser, db: Db):
    """AC-03.f: deletion is blocked while you are the only Owner of a Project."""
    rows = (await db.scalars(select(Membership).join(Project).where(Membership.user_id == user.id, Membership.role == Role.owner, Project.deleted_at.is_(None), Project.demo.is_(False), Project.personal_owner_id.is_(None)))).all()
    blocking = []
    for m in rows:
        owners = await db.scalar(select(func.count()).select_from(Membership).where(Membership.project_id == m.project_id, Membership.role == Role.owner))
        if owners == 1:
            p = await db.get(Project, m.project_id)
            blocking.append({"id": p.id, "name": p.name})
    return {"blocking": blocking}


class DeleteIn(BaseModel):
    confirm_email: str


@router.post("/delete", status_code=204)
async def delete_account(body: DeleteIn, response: Response, user: CurrentUser, db: Db):
    if body.confirm_email.strip().lower() != user.email:
        raise ApiError(422, "confirm", "Type your email address to confirm.")
    if (await delete_check(user, db))["blocking"]:
        raise ApiError(409, "only_owner", "You are the only Owner of a Project. Transfer it or delete it first.")
    user.deleted_at = datetime.now(UTC)
    user.email = f"deleted+{user.id}@icurus.invalid"
    user.name = "Former member"
    user.password_hash = None
    user.google_sub = None
    await revoke_sessions(db, user.id)
    audit(db, "account.deleted", actor=user.id)
    await db.commit()
    response.delete_cookie(COOKIE, path="/")


# ---------- usage (AC-03.e) ----------


@router.get("/usage")
async def usage(user: CurrentUser, db: Db):
    from icurus.core.config import settings

    start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    rows = (await db.execute(select(Pipeline.plan, Result.project_id).join(Result, Result.pipeline_id == Pipeline.id).where(Result.author_id == user.id, Result.created_at >= start, Result.status != "cancelled"))).all()
    used = sum((p or {}).get("estimate", {}).get("compute_units", 0) for p, _ in rows)
    runs = len(rows)
    s = settings()
    from icurus.conversation import quota

    answers = {"used_today": await quota.used_today(db, user.id), "remaining_today": await quota.remaining(db, user.id), "daily_limits": s.mode_daily_quota}
    return {"period_start": start, "runs": runs, "units_used": round(used, 1), "units_limit": s.user_quota_units, "per_run_confirm": s.run_confirm_units, "per_run_limit": s.run_hard_limit_units, "max_region_km2": s.max_region_km2, "answers": answers}
