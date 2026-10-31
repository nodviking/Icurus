"""Comments (WS-12): on a Result version, a Paper block, or a point on the globe with its camera.
Replies, @mentions and Resolve; anyone in the Project may comment, Viewers included."""

from __future__ import annotations

import re
from datetime import UTC, datetime

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from icurus.api.deps import AsViewer, CurrentUser, Db
from icurus.core.errors import ApiError, not_found
from icurus.core.events import broker
from icurus.core.notify import notify
from icurus.db.models import Comment, PaperBlock, Result, User

router = APIRouter(tags=["comments"])


def comment_out(c: Comment, users: dict[str, User]) -> dict:
    u = users.get(c.author_id)
    return {
        "id": c.id,
        "anchor": c.anchor,
        "lon": c.lon,
        "lat": c.lat,
        "cam": c.cam,
        "parent_id": c.parent_id,
        "author": {"id": c.author_id, "name": u.name if u else "Former member", "initials": u.initials if u else "?"},
        "text": "" if c.deleted_at else c.text,
        "deleted": c.deleted_at is not None,
        "resolved": c.resolved,
        "created_at": c.created_at,
    }


@router.get("/projects/{project_id}/comments")
async def list_comments(pm: AsViewer, db: Db, anchor: str | None = None, status: str = "all"):
    p, _ = pm
    q = select(Comment).where(Comment.project_id == p.id)
    if anchor:
        q = q.where(Comment.anchor == anchor)
    rows = (await db.scalars(q.order_by(Comment.created_at))).all()
    roots = {c.id for c in rows if not c.parent_id}
    if status == "open":
        keep = {c.id for c in rows if not c.parent_id and not c.resolved}
    elif status == "resolved":
        keep = {c.id for c in rows if not c.parent_id and c.resolved}
    else:
        keep = roots
    rows = [c for c in rows if (c.parent_id or c.id) in keep]
    users = {u.id: u for u in (await db.scalars(select(User).where(User.id.in_({c.author_id for c in rows})))).all()} if rows else {}
    return [comment_out(c, users) for c in rows]


class CommentIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    anchor: str | None = Field(None, pattern=r"^(result:[\w.]+|block:\w+|point)$")
    lon: float | None = Field(None, ge=-180, le=180)
    lat: float | None = Field(None, ge=-90, le=90)
    cam: dict | None = None
    parent_id: str | None = None


@router.post("/projects/{project_id}/comments", status_code=201)
async def add_comment(body: CommentIn, pm: AsViewer, user: CurrentUser, db: Db):
    p, _ = pm
    parent = None
    if body.parent_id:
        parent = await db.get(Comment, body.parent_id)
        if not parent or parent.project_id != p.id:
            raise not_found("This Comment")
        anchor, lon, lat, cam = parent.anchor, parent.lon, parent.lat, parent.cam
    else:
        if not body.anchor:
            raise ApiError(422, "invalid", "A Comment needs an anchor.")
        anchor, lon, lat, cam = body.anchor, body.lon, body.lat, body.cam
        if anchor.startswith("result:"):
            r = await db.get(Result, anchor.split(":", 1)[1])
            if not r or r.project_id != p.id:
                raise not_found("This Result")
        elif anchor.startswith("block:"):
            b = await db.get(PaperBlock, anchor.split(":", 1)[1])
            if not b or b.project_id != p.id:
                raise not_found("This block")
        elif lon is None or lat is None:
            raise ApiError(422, "invalid", "A pinned Comment needs a point.")
    c = Comment(project_id=p.id, anchor=anchor, lon=lon, lat=lat, cam=cam, parent_id=parent.id if parent else None, author_id=user.id, text=body.text.strip())
    db.add(c)
    await db.flush()
    root = parent.id if parent else c.id
    link = f"/projects/{p.id}?{_where(anchor)}&comment={root}"
    if parent and parent.author_id != user.id:
        await notify(db, parent.author_id, "comment_reply", f"{user.name} replied to your Comment", link, p.id, target=f"comment:{root}")
    for handle in set(re.findall(r"@([\w.]+)", c.text)):
        who = next((m.user for m in p.memberships if m.user.name.lower().replace(" ", "").startswith(handle.lower().replace(".", ""))), None)
        if who and who.id != user.id:
            await notify(db, who.id, "mentioned_comment", f"{user.name} mentioned you in a Comment", link, p.id, target=f"comment:{root}")
    await db.commit()
    broker.publish(p.id, {"type": "comments_changed", "anchor": anchor})
    return comment_out(c, {user.id: user})


def _where(anchor: str) -> str:
    if anchor.startswith("result:"):
        return f"left=results&sel={anchor}"
    if anchor.startswith("block:"):
        return f"split=paper&sel={anchor}"
    return "view=globe"


class CommentPatch(BaseModel):
    resolved: bool | None = None
    text: str | None = Field(None, min_length=1, max_length=4000)


@router.patch("/projects/{project_id}/comments/{cid}")
async def patch_comment(cid: str, body: CommentPatch, pm: AsViewer, user: CurrentUser, db: Db):
    p, _ = pm
    c = await db.get(Comment, cid)
    if not c or c.project_id != p.id:
        raise not_found("This Comment")
    if body.text is not None:
        if c.author_id != user.id:
            raise ApiError(403, "role", "Only the author can edit a Comment.")
        c.text = body.text.strip()
    if body.resolved is not None:
        c.resolved = body.resolved
    await db.commit()
    broker.publish(p.id, {"type": "comments_changed", "anchor": c.anchor})
    return comment_out(c, {user.id: user})


@router.delete("/projects/{project_id}/comments/{cid}", status_code=204)
async def delete_comment(cid: str, pm: AsViewer, user: CurrentUser, db: Db):
    p, m = pm
    c = await db.get(Comment, cid)
    if not c or c.project_id != p.id:
        raise not_found("This Comment")
    if c.author_id != user.id and m.role.value != "owner":
        raise ApiError(403, "role", "Only the author or an Owner can delete a Comment.")
    c.deleted_at = datetime.now(UTC)
    await db.commit()
    broker.publish(p.id, {"type": "comments_changed", "anchor": c.anchor})
