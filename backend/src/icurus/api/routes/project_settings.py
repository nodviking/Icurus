"""Project settings (WS-16): defaults for new plans, members and access requests, quotas, the audit
log and the danger zone. Non-Owners see General read-only; Owner sections are hidden from them."""

from __future__ import annotations

import re
from datetime import UTC, datetime

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from icurus.api.deps import AsOwner, AsViewer, CurrentUser, Db
from icurus.api.routes.projects import _check_ref
from icurus.api.routes.science import quota
from icurus.api.schemas import REF_PATTERN
from icurus.core.audit import audit
from icurus.core.errors import ApiError, not_found
from icurus.core.notify import notify
from icurus.db.models import AccessRequest, AuditEvent, Membership, Role, User

router = APIRouter(tags=["project settings"])


class Defaults(BaseModel):
    max_cloud: float | None = Field(None, ge=0, le=100)
    season: str | None = Field(None, pattern="^(post_monsoon|summer|monsoon|spring|dry|winter|autumn)$")
    source: str | None = Field(None, pattern="^(sentinel-2-l2a|landsat-c2-l2)$")
    quota_units: float | None = Field(None, ge=0, le=100000)


@router.get("/projects/{project_id}/settings")
async def get_settings(pm: AsViewer, db: Db):
    p, m = pm
    s = p.settings or {}
    return {"name": p.name, "description": p.description, "theme": p.theme, "subdomain": p.subdomain, "ref": p.ref, "defaults": s.get("defaults", {}), "quota": await quota(db, p.id), "can_edit": m.role == Role.owner}


class GeneralIn(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=80)
    description: str | None = Field(None, max_length=2000)
    theme: str | None = Field(None, max_length=20)
    subdomain: str | None = Field(None, max_length=80)
    ref: str | None = Field(None, max_length=40)
    defaults: Defaults | None = None


@router.patch("/projects/{project_id}/settings")
async def save_settings(body: GeneralIn, pm: AsOwner, user: CurrentUser, db: Db):
    p, _ = pm
    if body.name:
        p.name = body.name
    if body.description is not None:
        p.description = body.description
    if body.theme:
        p.theme = body.theme
    if body.subdomain is not None:
        p.subdomain = body.subdomain.strip() or None
    if body.ref is not None:
        ref = body.ref.strip() or None
        if ref and not re.match(REF_PATTERN, ref):
            raise ApiError(422, "invalid", "A reference uses letters, numbers and . _ / - only.")
        await _check_ref(db, user.id, ref, keep=p.id)
        p.ref = ref
    if body.defaults:
        p.settings = {**(p.settings or {}), "defaults": {k: v for k, v in body.defaults.model_dump().items() if v is not None}}
    audit(db, "project.settings_changed", actor=user.id, project=p.id)
    await db.commit()
    return await get_settings(pm, db)


@router.get("/projects/{project_id}/access-requests")
async def access_requests(pm: AsOwner, db: Db):
    p, _ = pm
    rows = (await db.scalars(select(AccessRequest).where(AccessRequest.project_id == p.id, AccessRequest.status == "open").order_by(AccessRequest.created_at.desc()))).all()
    users = {u.id: u for u in (await db.scalars(select(User).where(User.id.in_({r.user_id for r in rows})))).all()} if rows else {}
    return [{"id": r.id, "user": {"id": r.user_id, "name": users[r.user_id].name, "email": users[r.user_id].email}, "message": r.message, "created_at": r.created_at} for r in rows if r.user_id in users]


class AnswerIn(BaseModel):
    approve: bool
    role: Role = Role.viewer


@router.post("/projects/{project_id}/access-requests/{rid}")
async def answer_request(rid: int, body: AnswerIn, pm: AsOwner, user: CurrentUser, db: Db):
    p, _ = pm
    r = await db.get(AccessRequest, rid)
    if not r or r.project_id != p.id or r.status != "open":
        raise not_found("This request")
    r.status = "approved" if body.approve else "denied"
    if body.approve and not any(m.user_id == r.user_id for m in p.memberships):
        db.add(Membership(project_id=p.id, user_id=r.user_id, role=body.role))
        await notify(db, r.user_id, "role_changed", f"{user.name} let you into {p.name} as {body.role.value.title()}", f"/projects/{p.id}", p.id)
    audit(db, "access." + r.status, actor=user.id, project=p.id, target=r.user_id)
    await db.commit()
    return {"status": r.status}


@router.get("/projects/{project_id}/audit")
async def audit_log(pm: AsOwner, db: Db, before: int | None = None, limit: int = 100):
    """Append-only (R-17); Owners only."""
    p, _ = pm
    q = select(AuditEvent).where(AuditEvent.project_id == p.id)
    if before:
        q = q.where(AuditEvent.id < before)
    rows = (await db.scalars(q.order_by(AuditEvent.id.desc()).limit(min(limit, 500)))).all()
    users = {u.id: u.name for u in (await db.scalars(select(User).where(User.id.in_({r.actor_id for r in rows if r.actor_id})))).all()} if rows else {}
    return [{"id": r.id, "at": r.at, "actor": users.get(r.actor_id, "System"), "action": r.action, "target": r.target, "detail": r.detail, "trace_id": r.trace_id} for r in rows]


class TransferIn(BaseModel):
    user_id: str


@router.post("/projects/{project_id}/transfer")
async def transfer(body: TransferIn, pm: AsOwner, user: CurrentUser, db: Db):
    """Danger zone: make another member the Owner; you become an Editor."""
    p, me = pm
    m = next((x for x in p.memberships if x.user_id == body.user_id), None)
    if not m or m.user_id == user.id:
        raise ApiError(422, "invalid", "Choose another member of this Project.")
    m.role = Role.owner
    me.role = Role.editor
    audit(db, "project.transferred", actor=user.id, project=p.id, target=body.user_id)
    await notify(db, body.user_id, "role_changed", f"{user.name} made you the Owner of {p.name}", f"/projects/{p.id}", p.id)
    await db.commit()
    return {"owner": body.user_id, "at": datetime.now(UTC)}
