"""Notifications (ICU-IA-001 §13): in app, and by email where the member's preference allows.
Notifications of the same kind on the same object within ten minutes are grouped."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from icurus.core import mail
from icurus.core.config import settings
from icurus.core.events import broker
from icurus.db.models import Notification, User

# event -> (label, in app default, email default, in-app fixed on)
EVENTS = {
    "invited": ("You are invited to a Project", True, True, True),
    "invitation_accepted": ("Your invitation was accepted", True, False, False),
    "mentioned_thread": ("Mentioned in a Thread", True, True, False),
    "mentioned_comment": ("Mentioned in a Comment", True, True, False),
    "comment_reply": ("Reply to your Comment", True, False, False),
    "run_finished": ("Your run finished", True, False, False),
    "run_failed": ("Your run failed", True, False, False),
    "benchmark_finished": ("Benchmark finished", True, False, False),
    "newer_version": ("Newer version of an embedded Result", True, False, False),
    "access_requested": ("Access requested", True, True, False),
    "role_changed": ("Your role changed or you were removed", True, True, True),
    "quota_near_limit": ("Quota near limit (80 %)", True, True, False),
    "thread_shared": ("A Thread was shared with you", True, False, False),
    "invitation_declined": ("Your invitation was declined", True, False, False),
}
TABS = {"mentions": {"mentioned_thread", "mentioned_comment", "comment_reply"}, "runs": {"run_finished", "run_failed", "benchmark_finished", "newer_version", "quota_near_limit"}, "invitations": {"invited", "invitation_accepted", "invitation_declined", "access_requested", "role_changed"}}


def pref(user: User, kind: str, channel: str) -> bool:
    _label, app, email, fixed = EVENTS.get(kind, (kind, True, False, False))
    if channel == "app" and fixed:
        return True
    return bool((user.prefs or {}).get(f"{kind}.{channel}", app if channel == "app" else email))


async def notify(db: AsyncSession, user_id: str, kind: str, text: str, link: str, project_id: str | None = None, target: str | None = None, email_subject: str | None = None) -> None:
    user = await db.get(User, user_id)
    if not user or user.deleted_at:
        return
    if pref(user, kind, "app"):
        recent = await db.scalar(select(Notification).where(Notification.user_id == user_id, Notification.kind == kind, Notification.target == target, Notification.read_at.is_(None), Notification.created_at > datetime.now(UTC) - timedelta(minutes=10))) if target else None
        if recent:
            recent.count += 1
            recent.text, recent.link, recent.created_at = text, link, datetime.now(UTC)
        else:
            db.add(Notification(user_id=user_id, kind=kind, project_id=project_id, text=text, link=link, target=target))
        if project_id:
            broker.publish(project_id, {"type": "notification", "to": user_id, "kind": kind, "text": text, "link": link})
    if pref(user, kind, "email"):
        await mail.send(user.email, email_subject or text, f"{text}\n\nOpen it in ICURUS: {settings().web_origin}{link}\n\nYou can change which emails you get in Settings, Notifications.")
