"""Projects, membership and access requests (AC-01, WS-01, IA §12)."""

import logging
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from icurus.api.deps import AsOwner, AsViewer, CurrentUser, Db
from icurus.api.routes.invitations import send_invitation
from icurus.api.schemas import AccessRequestIn, InviteIn, ProjectIn, ProjectOut, ProjectPatch, ProjectSummary, UserOut
from icurus.core.audit import audit
from icurus.core.errors import ApiError, not_found
from icurus.core.notify import notify
from icurus.db.models import AccessRequest, Answer, Membership, Project, Result, Role, membership_load, project_load

router = APIRouter(tags=["projects"])
log = logging.getLogger("icurus.projects")


def _out(p: Project, m: Membership) -> ProjectOut:
    owner = next(x.user for x in p.memberships if x.role == Role.owner)
    return ProjectOut(**ProjectSummary.of(p, m).model_dump(), created_at=p.created_at, owner=UserOut.of(owner), theme=p.theme, subdomain=p.subdomain, ref=p.ref)


@router.get("/projects", response_model=list[ProjectSummary])
async def list_projects(user: CurrentUser, db: Db):
    rows = (await db.scalars(select(Membership).join(Project).where(Membership.user_id == user.id, Project.deleted_at.is_(None), Project.personal_owner_id.is_(None)).order_by(Project.last_activity.desc()).options(*membership_load()))).all()
    ids = [m.project_id for m in rows]
    counts: dict[str, int] = {}
    if ids:
        # a land run done for an answer is listed through that answer, so it counts once
        for model, standalone in ((Result, Result.answer_id.is_(None)), (Answer, Answer.status == "complete")):
            q = select(model.project_id, func.count()).where(model.project_id.in_(ids), model.deleted_at.is_(None), standalone)
            if model is Result:
                q = q.where(Result.status == "complete")
            for pid, n in (await db.execute(q.group_by(model.project_id))).all():
                counts[pid] = counts.get(pid, 0) + n
    return [ProjectSummary.of(m.project, m, counts.get(m.project_id, 0)) for m in rows]


async def _check_ref(db: Db, user_id: str, ref: str | None, keep: str | None = None) -> None:
    """A reference identifies a Project among those its people work on."""
    if not ref:
        return
    clash = await db.scalar(select(Project.id).join(Membership).where(Membership.user_id == user_id, Project.ref == ref, Project.deleted_at.is_(None), Project.id != (keep or "")))
    if clash:
        raise ApiError(409, "ref_taken", f"You already have a Project with the reference {ref}.")


async def _create(db: Db, user, name: str, description: str = "", theme: str | None = None, demo: bool = False, **more) -> tuple[Project, Membership]:
    p = Project(name=name.strip(), description=description, theme=theme, demo=demo, memberships=[], **more)
    db.add(p)
    await db.flush()
    m = Membership(project_id=p.id, user_id=user.id, role=Role.owner)
    db.add(m)
    await db.flush()
    audit(db, "project.created", actor=user.id, project=p.id, demo=demo)
    await db.commit()
    db.expunge_all()
    p = await db.scalar(select(Project).where(Project.id == p.id).options(*project_load()))
    return p, next(x for x in p.memberships if x.user_id == user.id)


@router.post("/projects", response_model=ProjectOut, status_code=201)
async def create_project(body: ProjectIn, user: CurrentUser, db: Db):
    if not user.email_verified:
        raise ApiError(403, "unverified", "Verify your email to create Projects.")
    if not body.name.strip():
        raise ApiError(422, "invalid", "Give your Project a name.")
    ref = (body.ref or "").strip() or None
    await _check_ref(db, user.id, ref)
    p, m = await _create(db, user, body.name, body.description, body.theme, subdomain=(body.subdomain or "").strip() or None, ref=ref)
    invited, failed = [], []
    for c in {c.email.lower(): c for c in body.contributors}.values():
        email = c.email.lower()
        if email == user.email.lower():
            continue
        try:
            await send_invitation(db, p, user, InviteIn(email=email, role=Role.viewer if c.role == Role.viewer else Role.editor))
            invited.append(email)
        except Exception:
            await db.rollback()
            log.warning("could not invite a contributor to %s", p.id, exc_info=True)
            failed.append(email)
    if invited or failed:
        await db.refresh(p)
    return _out(p, m).model_copy(update={"invited": invited, "not_invited": failed})


async def personal_workspace(db: Db, user) -> Project:
    """Holds the Regions, uploads and land Results of the user's independent chats. Their
    conversations themselves have no Project at all (project_id NULL)."""
    found = await db.scalar(select(Project).where(Project.personal_owner_id == user.id).options(*project_load()))
    if found:
        return found
    try:
        p, _ = await _create(db, user, "Independent chats", personal_owner_id=user.id)
        return p
    except IntegrityError:  # two tabs asked at once: the constraint keeps it to one
        await db.rollback()
        return await db.scalar(select(Project).where(Project.personal_owner_id == user.id).options(*project_load()))


@router.get("/me/workspace")
async def my_workspace(user: CurrentUser, db: Db):
    """Where independent chats keep their work; the app opens it at /chat."""
    if not user.email_verified:
        raise ApiError(403, "unverified", "Verify your email to start a chat.")
    return {"id": (await personal_workspace(db, user)).id}


@router.get("/me/colleagues")
async def colleagues(user: CurrentUser, db: Db):
    """People already in a Project with this user, offered when adding contributors. Other accounts
    are not searchable: an unknown email simply gets an invitation."""
    mine = select(Membership.project_id).where(Membership.user_id == user.id)
    rows = (await db.scalars(select(Membership).join(Project).where(Membership.project_id.in_(mine), Membership.user_id != user.id, Project.deleted_at.is_(None), Project.personal_owner_id.is_(None)).options(*membership_load()))).all()
    people = {m.user_id: m.user for m in rows if m.user.deleted_at is None}
    return sorted(({"id": u.id, "name": u.name, "email": u.email, "initials": u.initials} for u in people.values()), key=lambda u: u["name"].lower())


@router.post("/projects/demo", response_model=ProjectOut, status_code=201)
async def demo_project(user: CurrentUser, db: Db):
    """The personal Demo Project copy (DQ-9). One per user; opening it again returns the same copy."""
    existing = await db.scalar(select(Membership).join(Project).where(Membership.user_id == user.id, Project.demo.is_(True), Project.deleted_at.is_(None)).options(*membership_load()))
    if existing:
        return _out(existing.project, existing)
    p, m = await _create(db, user, "Demo Project", "A finished study of vegetation loss around Joshimath and a flood in Assam, with real computations on stored demo inputs.", "vegetation", demo=True)
    from icurus.seed import copy_demo

    await copy_demo(db, p, user.id)
    await db.commit()
    return _out(p, m)


@router.get("/projects/{project_id}", response_model=ProjectOut)
async def get_project(pm: AsViewer):
    return _out(*pm)


@router.patch("/projects/{project_id}", response_model=ProjectOut)
async def patch_project(body: ProjectPatch, pm: AsOwner, user: CurrentUser, db: Db):
    p, m = pm
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(p, k, v)
    audit(db, "project.updated", actor=user.id, project=p.id, fields=list(body.model_dump(exclude_none=True)))
    await db.commit()
    return _out(p, m)


@router.delete("/projects/{project_id}", status_code=204)
async def delete_project(pm: AsOwner, user: CurrentUser, db: Db):
    p, _ = pm
    p.deleted_at = datetime.now(UTC)
    audit(db, "project.deleted", actor=user.id, project=p.id, name=p.name)
    await db.commit()


@router.post("/projects/{project_id}/leave", status_code=204)
async def leave_project(pm: AsViewer, user: CurrentUser, db: Db):
    p, m = pm
    if m.role == Role.owner and sum(x.role == Role.owner for x in p.memberships) == 1:
        raise ApiError(409, "last_owner", "You are the only Owner. Make someone else an Owner first, or delete the Project.")
    await db.delete(m)
    audit(db, "member.left", actor=user.id, project=p.id)
    await db.commit()


@router.post("/projects/{project_id}/access-requests", status_code=201)
async def request_access(project_id: str, body: AccessRequestIn, user: CurrentUser, db: Db):
    """WS-01.d. Notifies Owners ("Access requested"); a second request within 24 hours is refused."""
    p = await db.get(Project, project_id, options=project_load())
    if not p or p.deleted_at:
        raise not_found("This Project")
    if any(x.user_id == user.id for x in p.memberships):
        raise ApiError(409, "already_member", "You are already a member of this Project.")
    recent = await db.scalar(select(AccessRequest).where(AccessRequest.project_id == p.id, AccessRequest.user_id == user.id, AccessRequest.created_at > datetime.now(UTC) - timedelta(hours=24)))
    if recent:
        raise ApiError(429, "already_requested", "You asked less than 24 hours ago. The Owners have your request.")
    db.add(AccessRequest(project_id=p.id, user_id=user.id, message=body.message))
    for o in (x for x in p.memberships if x.role == Role.owner):
        await notify(db, o.user_id, "access_requested", f"{user.name} asked to join {p.name}", f"/projects/{p.id}/settings/members", p.id, target=f"access:{p.id}")
    audit(db, "access.requested", actor=user.id, project=p.id)
    await db.commit()
    return {"status": "sent"}

