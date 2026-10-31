"""Invitations: signed, single-use, expiring links bound to one email (D-7; AU-03, WS-13)."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from icurus.api.deps import AsOwner, CurrentUser, Db, OptionalUser
from icurus.api.schemas import InviteIn, UserOut
from icurus.core import mail
from icurus.core.audit import audit
from icurus.core.config import settings
from icurus.core.errors import ApiError, not_found
from icurus.core.ids import digest, token
from icurus.core.notify import notify
from icurus.db.models import Invitation, Membership, Notification, Project, Role, User

router = APIRouter(tags=["invitations"])
DAYS = 7


def _mask(email: str) -> str:
    local, _, domain = email.partition("@")
    return f"{local[:2]}•••@{domain}"


def _status(inv: Invitation) -> str:
    if inv.status == "pending" and inv.expires_at < datetime.now(UTC):
        return "expired"
    return inv.status


@router.post("/projects/{project_id}/invitations", status_code=201)
async def invite(body: InviteIn, pm: AsOwner, user: CurrentUser, db: Db):
    return await send_invitation(db, pm[0], user, body)


async def send_invitation(db: Db, p: Project, user: User, body: InviteIn) -> dict:
    email = body.email.lower()
    if any(x.user.email == email for x in p.memberships):
        raise ApiError(409, "already_member", "This person is already a member.")
    raw = token()
    inv = Invitation(token_hash=digest(raw), project_id=p.id, inviter_id=user.id, email=email, role=body.role, expires_at=datetime.now(UTC) + timedelta(days=DAYS))
    db.add(inv)
    invitee = await db.scalar(select(User).where(User.email == email))
    if invitee:
        # the invitation email below is the email; in app only here
        db.add(Notification(user_id=invitee.id, kind="invited", project_id=p.id, text=f"{user.name} invited you to {p.name} as {body.role.value.title()}", link=f"/invite/{raw}", target=f"invite:{p.id}"))
    audit(db, "invitation.sent", actor=user.id, project=p.id, target=email, role=body.role.value)
    await db.commit()
    await mail.send(email, f"{user.name} invited you to {p.name} on ICURUS", f"{user.name} invited you to join the Project “{p.name}” as {body.role.value.title()}.\n\nOpen this link to join:\n{settings().web_origin}/invite/{raw}\n\nThe invitation expires in {DAYS} days.")
    return {"id": inv.id, "email": email, "role": body.role, "status": "pending", "expires_at": inv.expires_at}


async def _by_token(db: Db, raw: str) -> Invitation:
    inv = await db.scalar(select(Invitation).where(Invitation.token_hash == digest(raw)).options(joinedload(Invitation.project).selectinload(Project.memberships).joinedload(Membership.user)))
    if not inv:
        raise not_found("This invitation")
    return inv


@router.get("/invitations/{raw}")
async def view_invitation(raw: str, user: OptionalUser, db: Db):
    """AU-03. Only the Project's name and size are shown before joining; nothing when withdrawn."""
    inv = await _by_token(db, raw)
    status = _status(inv)
    project = None
    if status in ("pending", "accepted"):
        project = {"name": inv.project.name, "members": len(inv.project.memberships), "results": 0}
    return {
        "status": status,
        "role": inv.role,
        "inviter": {"name": inv.inviter.name, "initials": inv.inviter.initials},
        "project": project,
        "email_masked": _mask(inv.email),
        "for_current_user": None if not user else user.email == inv.email,
        "expires_at": inv.expires_at,
    }


async def _accept(db: Db, inv: Invitation, user: User) -> dict:
    if _status(inv) != "pending":
        raise ApiError(410, f"invitation_{_status(inv)}", "This invitation can no longer be used.")
    if inv.email != user.email:
        raise ApiError(403, "other_email", "This invitation is for another email.")
    if not any(m.user_id == user.id for m in inv.project.memberships):
        db.add(Membership(project_id=inv.project_id, user_id=user.id, role=inv.role))
    inv.status = "accepted"
    user.email_verified = True  # the invitation link proves the address
    await notify(db, inv.inviter_id, "invitation_accepted", f"{user.name} joined {inv.project.name}", f"/projects/{inv.project_id}?share=people", inv.project_id)
    audit(db, "member.joined", actor=user.id, project=inv.project_id, role=inv.role.value)
    await db.commit()
    return {"project_id": inv.project_id, "role": inv.role}


@router.post("/invitations/{raw}/accept")
async def accept(raw: str, user: CurrentUser, db: Db):
    return await _accept(db, await _by_token(db, raw), user)


@router.post("/invitations/{raw}/decline", status_code=204)
async def decline(raw: str, user: CurrentUser, db: Db):
    inv = await _by_token(db, raw)
    if inv.email != user.email or _status(inv) != "pending":
        raise ApiError(410, "invitation_closed", "This invitation can no longer be used.")
    inv.status = "declined"
    await notify(db, inv.inviter_id, "invitation_declined", f"{user.name} declined to join {inv.project.name}", f"/projects/{inv.project_id}?share=people", inv.project_id)
    await db.commit()


@router.post("/invitations/{raw}/request", status_code=204)
async def request_new(raw: str, user: CurrentUser, db: Db):
    """"Ask for a new invitation" sends an access request to the Owners (AU-03.c)."""
    inv = await _by_token(db, raw)
    for o in (m for m in inv.project.memberships if m.role == Role.owner):
        await notify(db, o.user_id, "access_requested", f"{user.name} asked for a new invitation to {inv.project.name}", f"/projects/{inv.project_id}/settings/members", inv.project_id, target=f"access:{inv.project_id}")
    await db.commit()


@router.get("/me/invitations")
async def my_invitations(user: CurrentUser, db: Db):
    rows = (await db.scalars(select(Invitation).where(Invitation.email == user.email, Invitation.status == "pending", Invitation.expires_at > datetime.now(UTC)))).all()
    return [{"id": i.id, "project": {"id": i.project_id, "name": i.project.name}, "inviter": UserOut.of(i.inviter), "email": i.email, "role": i.role, "status": "pending", "expires_at": i.expires_at} for i in rows]


@router.post("/me/invitations/{inv_id}/{answer}")
async def answer_mine(inv_id: str, answer: str, user: CurrentUser, db: Db):
    inv = await db.get(Invitation, inv_id, options=[joinedload(Invitation.project).selectinload(Project.memberships).joinedload(Membership.user)])
    if not inv or inv.email != user.email:
        raise not_found("This invitation")
    if answer == "accept":
        return await _accept(db, inv, user)
    if answer == "decline":
        inv.status = "declined"
        await db.commit()
        return {"status": "declined"}
    raise not_found()
