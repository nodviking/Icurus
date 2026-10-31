"""Sharing (WS-13): members and roles, pending invitations, and Snapshots with their public viewer
(PB-03). A Snapshot never computes on open, needs no account, and can be withdrawn (R-18)."""

from __future__ import annotations

import asyncio
import io
import json
import time
from collections import defaultdict
from datetime import UTC, datetime, timedelta

import numpy as np
from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from icurus.api.deps import AsOwner, AsViewer, CurrentUser, Db
from icurus.api.routes.science import result_out
from icurus.api.schemas import UserOut
from icurus.core import mail
from icurus.core.audit import audit
from icurus.core.config import settings
from icurus.core.errors import ApiError, not_found
from icurus.core.ids import digest, token
from icurus.core.notify import notify
from icurus.core.storage import store
from icurus.core.tiles import render
from icurus.db.models import RANK, Invitation, Pipeline, Project, Region, Result, Role, Snapshot, User

router = APIRouter(tags=["share"])


# ---------- members ----------


@router.get("/projects/{project_id}/members")
async def members(pm: AsViewer, db: Db):
    p, me = pm
    out = [{"user": UserOut.of(m.user).model_dump(), "role": m.role, "since": m.created_at} for m in sorted(p.memberships, key=lambda m: (-RANK[m.role], m.created_at))]
    pending = []
    if me.role == Role.owner:
        rows = (await db.scalars(select(Invitation).where(Invitation.project_id == p.id, Invitation.status == "pending", Invitation.expires_at > datetime.now(UTC)).order_by(Invitation.created_at.desc()))).all()
        pending = [{"id": i.id, "email": i.email, "role": i.role, "expires_at": i.expires_at, "status": "Waiting"} for i in rows]
    return {"members": out, "pending": pending}


class RoleIn(BaseModel):
    role: Role


@router.patch("/projects/{project_id}/members/{user_id}")
async def change_role(user_id: str, body: RoleIn, pm: AsOwner, user: CurrentUser, db: Db):
    """Immediate and audited (R-17). The last Owner cannot be demoted."""
    p, _ = pm
    m = next((x for x in p.memberships if x.user_id == user_id), None)
    if not m:
        raise not_found("This member")
    owners = [x for x in p.memberships if x.role == Role.owner]
    if m.role == Role.owner and body.role != Role.owner and len(owners) == 1:
        raise ApiError(409, "last_owner", "The last Owner cannot be demoted. Make someone else an Owner first.")
    old = m.role
    m.role = body.role
    audit(db, "member.role_changed", actor=user.id, project=p.id, target=user_id, old=old.value, new=body.role.value)
    if user_id != user.id:
        await notify(db, user_id, "role_changed", f"{user.name} changed your role in {p.name} to {body.role.value.title()}", f"/projects/{p.id}", p.id)
    await db.commit()
    return {"user_id": user_id, "role": m.role}


@router.delete("/projects/{project_id}/members/{user_id}", status_code=204)
async def remove_member(user_id: str, pm: AsOwner, user: CurrentUser, db: Db):
    p, _ = pm
    m = next((x for x in p.memberships if x.user_id == user_id), None)
    if not m:
        raise not_found("This member")
    if m.role == Role.owner and sum(x.role == Role.owner for x in p.memberships) == 1:
        raise ApiError(409, "last_owner", "The last Owner cannot be removed.")
    await db.delete(m)
    audit(db, "member.removed", actor=user.id, project=p.id, target=user_id)
    await notify(db, user_id, "role_changed", f"{user.name} removed you from {p.name}", "/home", None)
    await db.commit()


@router.post("/projects/{project_id}/invitations/{inv_id}/resend", status_code=202)
async def resend_invitation(inv_id: str, pm: AsOwner, user: CurrentUser, db: Db):
    p, _ = pm
    inv = await db.get(Invitation, inv_id)
    if not inv or inv.project_id != p.id or inv.status != "pending":
        raise not_found("This invitation")
    raw = token()
    inv.token_hash = digest(raw)
    inv.expires_at = datetime.now(UTC) + timedelta(days=7)
    audit(db, "invitation.resent", actor=user.id, project=p.id, target=inv.email)
    await db.commit()
    await mail.send(inv.email, f"{user.name} invited you to {p.name} on ICURUS", f"{user.name} invited you to join the Project “{p.name}” as {inv.role.value.title()}.\n\nOpen this link to join:\n{settings().web_origin}/invite/{raw}\n\nThe invitation expires in 7 days.")
    return {"expires_at": inv.expires_at}


@router.delete("/projects/{project_id}/invitations/{inv_id}", status_code=204)
async def withdraw_invitation(inv_id: str, pm: AsOwner, user: CurrentUser, db: Db):
    p, _ = pm
    inv = await db.get(Invitation, inv_id)
    if not inv or inv.project_id != p.id:
        raise not_found("This invitation")
    inv.status = "revoked"
    audit(db, "invitation.withdrawn", actor=user.id, project=p.id, target=inv.email)
    await db.commit()


# ---------- snapshots ----------


class SnapshotIn(BaseModel):
    kind: str = Field("result", pattern="^(result|paper)$")
    result_id: str | None = None


def _snap_out(s: Snapshot, author: User | None = None) -> dict:
    return {"id": s.id, "token": s.token, "url": f"{settings().web_origin}/s/{s.token}", "kind": s.kind, "result_id": s.result_id, "title": s.title, "created_at": s.created_at, "revoked_at": s.revoked_at, "views": s.views, "author": {"name": author.name} if author else None}


@router.get("/projects/{project_id}/snapshots")
async def list_snapshots(pm: AsViewer, db: Db):
    p, _ = pm
    rows = (await db.scalars(select(Snapshot).where(Snapshot.project_id == p.id).order_by(Snapshot.created_at.desc()))).all()
    users = {u.id: u for u in (await db.scalars(select(User).where(User.id.in_({s.created_by for s in rows})))).all()} if rows else {}
    return [_snap_out(s, users.get(s.created_by)) for s in rows]


async def freeze_result(db: Db, p: Project, r: Result) -> dict:
    """Everything the viewer shows, copied now: values, grade, reasons, Evidence, layers (P7)."""
    out = result_out(r, full=True)
    region = await db.get(Region, r.region_id) if r.region_id else None
    pl = await db.get(Pipeline, r.pipeline_id)
    author = await db.get(User, r.author_id) if r.author_id else None
    out["region"] = {"name": region.name, "geometry": region.geometry, "bbox": region.bbox, "area_km2": region.area_km2} if region else None
    out["pipeline_summary"] = (pl.spec or {}).get("summary", []) if pl else []
    out["project"] = {"name": p.name, "demo": p.demo}
    out["author"] = {"name": author.name, "affiliation": author.affiliation} if author else None
    # tiles of a Snapshot go through the Snapshot, so withdrawing it closes them too
    for lay in out["layers"]:
        lay.pop("url", None)
    for lay in (out.get("outputs") or {}).get("layers", []):
        lay.pop("url", None)
    for lay in ((out.get("outputs") or {}).get("slider") or {}).values():
        lay.pop("url", None)
    return json.loads(json.dumps(out, default=str))


def render_preview(r: Result, project_id: str, snap_id: str) -> str | None:
    """Low-bandwidth first (NF-9): a pre-rendered image of the after-checks map over the true colour."""
    import rasterio
    from PIL import Image
    from rasterio.enums import Resampling

    from icurus.engine.outputs import CLASS_MAPS

    layers = {lay["kind"]: lay for lay in (r.outputs or {}).get("layers", [])}
    after = ((r.outputs or {}).get("slider") or {}).get("after")
    if "result" not in layers:
        return None
    s = store()
    with rasterio.open(s.local_path(layers["result"]["key"])) as src:
        f = max(1, max(src.width, src.height) // 1024)
        shape = (src.height // f, src.width // f)
        cls = src.read(1, out_shape=shape, resampling=Resampling.nearest)
    if after:
        with rasterio.open(s.local_path(after["key"])) as src:
            rgb = src.read(out_shape=(3, *shape), resampling=Resampling.average).transpose(1, 2, 0).astype("float32")
        base = np.concatenate([rgb, np.where(rgb.sum(axis=2, keepdims=True) > 0, 255, 0)], axis=2)
    else:
        base = np.zeros((*shape, 4), "float32")
        base[..., 3] = 255
        base[..., :3] = 235
    cmap = CLASS_MAPS[layers["result"]["style"].get("map", "change")]
    for v, (rr, gg, bb, aa) in cmap.items():
        m = cls == v
        a = aa / 255
        base[m, :3] = base[m, :3] * (1 - a) + np.array([rr, gg, bb]) * a
        base[m, 3] = 255
    img = Image.fromarray(base.clip(0, 255).astype("uint8"), "RGBA")
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    key = f"projects/{project_id}/snapshots/{snap_id}/preview.png"
    s.put_bytes(key, buf.getvalue())
    return key


@router.post("/projects/{project_id}/snapshots", status_code=201)
async def create_snapshot(body: SnapshotIn, pm: AsViewer, user: CurrentUser, db: Db):
    """Owners create Snapshots; Editors are reserved until OQ-13 is decided (DQ-6)."""
    p, m = pm
    if m.role != Role.owner:
        raise ApiError(403, "role", "Only Owners can create Snapshots for now.")
    snap = Snapshot(token=token(24), project_id=p.id, kind=body.kind, created_by=user.id, title="", frozen={})
    if body.kind == "result":
        r = await db.get(Result, body.result_id or "")
        if not r or r.project_id != p.id:
            raise not_found("This Result")
        if r.status != "complete":
            raise ApiError(409, "not_complete", "Only a complete Result can be shared.")
        snap.result_id = r.id
        snap.title = f"{r.title}, {(await db.get(Region, r.region_id)).name if r.region_id else ''}".strip(", ")
        snap.frozen = await freeze_result(db, p, r)
        db.add(snap)
        await db.flush()
        snap.preview_key = await asyncio.to_thread(render_preview, r, p.id, snap.id)
    else:
        try:
            from icurus.api.routes.paper import freeze_paper
        except ImportError as e:
            raise ApiError(409, "not_available", "Paper Snapshots arrive with the Paper.") from e

        snap.title = f"{p.name}, Paper"
        snap.frozen = await freeze_paper(db, p)
        db.add(snap)
        await db.flush()
    audit(db, "snapshot.created", actor=user.id, project=p.id, target=snap.id, kind=body.kind, result=snap.result_id)
    await db.commit()
    return _snap_out(snap, user)


@router.delete("/projects/{project_id}/snapshots/{snap_id}", status_code=204)
async def withdraw_snapshot(snap_id: str, pm: AsOwner, user: CurrentUser, db: Db):
    p, _ = pm
    s = await db.get(Snapshot, snap_id)
    if not s or s.project_id != p.id:
        raise not_found("This Snapshot")
    if not s.revoked_at:
        s.revoked_at = datetime.now(UTC)
        audit(db, "snapshot.withdrawn", actor=user.id, project=p.id, target=s.id)
        await db.commit()


# ---------- public viewer (no account) ----------

_misses: dict[str, list[float]] = defaultdict(list)


def _limit(request: Request) -> None:
    """Unknown tokens are rate limited so tokens cannot be guessed (PB-03.e)."""
    ip = request.client.host if request.client else "?"
    now = time.time()
    _misses[ip] = [t for t in _misses[ip] if now - t < 600]
    if len(_misses[ip]) >= 30:
        raise ApiError(429, "too_many_attempts", "Too many requests. Try again later.")


async def _live(db: Db, tok: str, request: Request) -> Snapshot:
    _limit(request)
    s = await db.scalar(select(Snapshot).where(Snapshot.token == tok))
    if not s:
        _misses[request.client.host if request.client else "?"].append(time.time())
        raise ApiError(404, "not_found", "We could not find this Snapshot.")
    if s.revoked_at:
        raise ApiError(410, "withdrawn", "This Snapshot was withdrawn.")
    return s


@router.get("/public/snapshots/{tok}")
async def view_snapshot(tok: str, request: Request, db: Db):
    s = await _live(db, tok, request)
    s.views += 1
    author = await db.get(User, s.created_by)
    await db.commit()
    return {"kind": s.kind, "title": s.title, "created_at": s.created_at, "shared_by": author.name if author else None, "preview": bool(s.preview_key), "frozen": s.frozen}


@router.get("/public/snapshots/{tok}/preview.png")
async def snapshot_preview(tok: str, request: Request, db: Db):
    s = await _live(db, tok, request)
    if not s.preview_key:
        raise not_found("This image")
    return Response(store().get_bytes(s.preview_key), media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})


@router.get("/public/snapshots/{tok}/tiles/{layer}/{z}/{x}/{y}.png")
async def snapshot_tile(tok: str, layer: int, z: int, x: int, y: int, request: Request, db: Db):
    from icurus.api.routes.tiles import EMPTY

    s = await _live(db, tok, request)
    layers = (s.frozen.get("outputs") or {}).get("layers", []) + list(((s.frozen.get("outputs") or {}).get("slider") or {}).values())
    if s.kind != "result" or not (0 <= layer < len(layers)):
        raise not_found("This layer")
    lay = layers[layer]
    png = await asyncio.to_thread(render, lay["key"], z, x, y, lay["style"])
    return Response(png or EMPTY, media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})


@router.get("/public/snapshots/{tok}/export")
async def snapshot_export(tok: str, format: str, request: Request, db: Db):
    """The frozen Evidence and Pipeline for a reader to reproduce the Result elsewhere (P4)."""
    s = await _live(db, tok, request)
    if s.kind != "result":
        raise not_found("This export")
    ev = s.frozen.get("evidence") or {}
    name = f"icurus-snapshot-{s.result_id}"
    if format == "pipeline":
        return Response(json.dumps(ev.get("reproduce", {}).get("json", {}), indent=2), media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{name}-pipeline.json"'})
    if format == "python":
        return Response(ev.get("reproduce", {}).get("python", ""), media_type="text/x-python", headers={"Content-Disposition": f'attachment; filename="{name}.py"'})
    if format == "json":
        body = {k: s.frozen.get(k) for k in ("id", "title", "version", "grade", "reasons", "values", "checks", "evidence")}
        return Response(json.dumps(body, indent=2, default=str), media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{name}.json"'})
    raise ApiError(422, "invalid", "Unknown export format.")

