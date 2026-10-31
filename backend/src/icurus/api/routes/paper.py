"""The Paper (WS-11): one per Project, blocks with block-level locking (D-4), figures that embed a
specific Result version (P5), and methods paragraphs assembled from the Evidence card by a template
so every sentence is traceable (ICU-VIS-001 §15.4)."""

from __future__ import annotations

import io
import json
import re
import zipfile
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from icurus.api.deps import AsEditor, AsViewer, CurrentUser, Db
from icurus.core.audit import audit
from icurus.core.errors import ApiError, not_found
from icurus.core.events import broker
from icurus.core.storage import store
from icurus.db.models import PaperBlock, Project, Region, Result, User

router = APIRouter(tags=["paper"])
LOCK_SECONDS = 45
TYPES = ("heading", "paragraph", "list", "quote", "figure", "table", "methods", "reference", "divider")


def _date(s: str) -> str:
    from datetime import date

    try:
        return date.fromisoformat(s[:10]).strftime("%-d %B %Y")
    except ValueError:
        return s


def methods_paragraph(r: Result, region: Region | None) -> list[dict]:
    """Template sentences from the Evidence card; each cites the Evidence fields it came from."""
    ev = r.evidence or {}
    data = [d for d in ev.get("data", []) if not d.get("role")]
    dates = sorted({d["date"] for d in data if d.get("date")})
    coll = data[0]["collection_title"] if data else "satellite"
    steps = ev.get("method", {}).get("steps", [])
    res = next((s["params"].get("resolution") for s in steps if s["tool"] == "T-05"), 10)
    idx = next((s["params"].get("name") for s in steps if s["tool"] in ("T-10", "T-11")), "an index")
    thr = r.values.get("threshold")
    checks = [c for c in r.checks if c["status"] != "not_applicable"]
    expl = r.values.get("explained_by_check_km2") or {}
    out = [
        {"text": f"We compared {coll} scenes from {' and '.join(_date(d) for d in dates[:2])}, aligned on a {res:g} m grid and masked for cloud, cloud shadow, cirrus and snow.", "cites": ["evidence.data", "evidence.method.steps"]},
        {"text": f"Change was measured as the difference in {idx}, with a change of {thr} or more counting as {r.values.get('measure', 'change')}.", "cites": ["evidence.method.steps"]},
        {"text": f"{len(checks)} Confounder checks were run ({', '.join(c['id'] for c in checks)}); {', '.join(f'{k} explains {v:.2f} km²' for k, v in expl.items() if v > 0) or 'none explained part of the change'}.", "cites": ["evidence.checks", "values.explained_by_check_km2"]},
        {"text": f"After checks, {r.values.get('after_checks_km2', 0):.2f} km² of {r.values.get('measure', 'change')} remains{f' in {region.name}' if region else ''}, with a provisional Trust grade of {r.grade} (ICURUS Result {r.id}, engine {ev.get('reproduce', {}).get('engine', '')}).", "cites": ["values.after_checks_km2", "grade", "evidence.reproduce"]},
    ]
    return out


async def block_out(db, b: PaperBlock, users: dict) -> dict:
    out = {"id": b.id, "type": b.type, "position": b.position, "content": b.content, "result_id": b.result_id, "updated_at": b.updated_at, "updated_by": b.updated_by, "lock": None, "figure": None, "newer": None}
    if b.locked_by and b.locked_until and b.locked_until > datetime.now(UTC):
        u = users.get(b.locked_by)
        out["lock"] = {"user_id": b.locked_by, "name": u.name if u else "A member", "initials": u.initials if u else "?"}
    if b.result_id:
        r = await db.get(Result, b.result_id)
        if r:
            latest = await db.scalar(select(func.max(Result.version)).where(Result.lineage == r.lineage, Result.status == "complete"))
            from icurus.api.routes.science import result_out

            ro = result_out(r)
            out["figure"] = {"id": r.id, "title": r.title, "version": r.version, "grade": r.grade, "status": r.status, "after_checks_km2": (r.values or {}).get("after_checks_km2"), "layers": ro["layers"], "preview_url": ro["preview_url"], "reasons": [c["reason"] for c in (r.checks or []) if c["status"] in ("warn", "fail", "could_not_run")]}
            if latest and latest > r.version and b.dismissed_version != latest:
                nv = await db.scalar(select(Result).where(Result.lineage == r.lineage, Result.version == latest))
                out["newer"] = {"id": nv.id, "version": nv.version, "grade": nv.grade, "threshold": (nv.values or {}).get("threshold")}
    return out


async def _blocks(db, project_id: str) -> list[PaperBlock]:
    return list((await db.scalars(select(PaperBlock).where(PaperBlock.project_id == project_id).order_by(PaperBlock.position))).all())


@router.get("/projects/{project_id}/paper")
async def get_paper(pm: AsViewer, db: Db):
    p, _ = pm
    blocks = await _blocks(db, p.id)
    users = {u.id: u for u in (await db.scalars(select(User).where(User.id.in_({b.locked_by for b in blocks if b.locked_by} | {b.updated_by for b in blocks if b.updated_by})))).all()} if blocks else {}
    authors = sorted({users[b.updated_by].name for b in blocks if b.updated_by in users})
    return {"title": (p.settings or {}).get("paper_title") or p.name, "authors": authors, "blocks": [await block_out(db, b, users) for b in blocks]}


class TitleIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)


@router.put("/projects/{project_id}/paper/title")
async def set_title(body: TitleIn, pm: AsEditor, db: Db):
    p, _ = pm
    p.settings = {**(p.settings or {}), "paper_title": body.title}
    await db.commit()
    broker.publish(p.id, {"type": "paper_changed"})
    return {"title": body.title}


class BlockIn(BaseModel):
    type: str = Field(pattern="^(" + "|".join(TYPES) + ")$")
    content: dict = Field(default_factory=dict)
    result_id: str | None = None
    after: str | None = None  # insert after this block; None = at the end


@router.post("/projects/{project_id}/paper/blocks", status_code=201)
async def add_block(body: BlockIn, pm: AsEditor, user: CurrentUser, db: Db):
    p, _ = pm
    blocks = await _blocks(db, p.id)
    if body.after:
        i = next((n for n, b in enumerate(blocks) if b.id == body.after), len(blocks) - 1)
        lo = blocks[i].position
        hi = blocks[i + 1].position if i + 1 < len(blocks) else lo + 2
        pos = (lo + hi) / 2
    else:
        pos = (blocks[-1].position + 1) if blocks else 1.0
    content = dict(body.content)
    if body.type == "figure" and content.get("visual_id") and not body.result_id:
        # an answer's visual (ICU-BE-003 UI-14): the static image of a visual in this Project
        from icurus.db.models import Answer, Visual

        v = await db.get(Visual, content["visual_id"])
        a = await db.get(Answer, v.answer_id) if v else None
        if not a or a.project_id != p.id:
            raise ApiError(422, "not_found", "This visual is not in the Project.")
        content = {"visual_id": v.id, "answer_id": a.id, "caption": content.get("caption") or (v.spec or {}).get("caption", ""), "title": (v.spec or {}).get("title", ""), "number": sum(1 for b in blocks if b.type == "figure") + 1}
    elif body.type in ("figure", "table", "methods"):
        r = await db.get(Result, body.result_id or "")
        if not r or r.project_id != p.id or r.status != "complete":
            raise ApiError(422, "not_complete", "Only a complete Result can go into the Paper.")
        if body.type == "methods":
            region = await db.get(Region, r.region_id) if r.region_id else None
            content = {"sentences": methods_paragraph(r, region), "generated": True, "source": r.id}
        if body.type == "figure":
            n = sum(1 for b in blocks if b.type == "figure") + 1
            content.setdefault("caption", "")
            content["number"] = n
    b = PaperBlock(project_id=p.id, position=pos, type=body.type, content=content, result_id=body.result_id, updated_by=user.id)
    db.add(b)
    audit(db, "paper.block_added", actor=user.id, project=p.id, target=b.id, type=body.type, result=body.result_id)
    await db.commit()
    broker.publish(p.id, {"type": "paper_changed", "block": b.id})
    return await block_out(db, b, {user.id: user})


async def _block(db, project_id: str, bid: str) -> PaperBlock:
    b = await db.get(PaperBlock, bid)
    if not b or b.project_id != project_id:
        raise not_found("This block")
    return b


def _locked_by_other(b: PaperBlock, uid: str) -> bool:
    return bool(b.locked_by and b.locked_by != uid and b.locked_until and b.locked_until > datetime.now(UTC))


@router.post("/projects/{project_id}/paper/blocks/{bid}/lock")
async def lock(bid: str, pm: AsEditor, user: CurrentUser, db: Db):
    """WS-11.e: a block being edited by someone else is read-only for you until they leave it.
    Locks expire unless renewed, so a closed tab never holds a block."""
    p, _ = pm
    b = await _block(db, p.id, bid)
    if _locked_by_other(b, user.id):
        raise ApiError(423, "locked", "Another member is editing this block.")
    b.locked_by, b.locked_until = user.id, datetime.now(UTC) + timedelta(seconds=LOCK_SECONDS)
    await db.commit()
    broker.publish(p.id, {"type": "paper_lock", "block": b.id, "user": {"id": user.id, "name": user.name, "initials": user.initials}})
    return {"locked_until": b.locked_until}


@router.delete("/projects/{project_id}/paper/blocks/{bid}/lock", status_code=204)
async def unlock(bid: str, pm: AsEditor, user: CurrentUser, db: Db):
    p, _ = pm
    b = await _block(db, p.id, bid)
    if b.locked_by == user.id:
        b.locked_by = b.locked_until = None
        await db.commit()
        broker.publish(p.id, {"type": "paper_lock", "block": b.id, "user": None})


class BlockPatch(BaseModel):
    content: dict | None = None
    position: float | None = None
    use_version: str | None = None  # WS-11.c Update
    keep: int | None = None  # WS-11.c Keep (dismiss this newer version)
    convert_plain: bool = False


@router.patch("/projects/{project_id}/paper/blocks/{bid}")
async def patch_block(bid: str, body: BlockPatch, pm: AsEditor, user: CurrentUser, db: Db):
    p, _ = pm
    b = await _block(db, p.id, bid)
    if _locked_by_other(b, user.id):
        raise ApiError(423, "locked", "Another member is editing this block.")
    if body.content is not None:
        if b.type == "methods" and (b.content or {}).get("generated") and not body.convert_plain:
            raise ApiError(409, "generated", "A generated methods paragraph changes only by converting it to plain text.")
        b.content = {**(b.content or {}), **body.content}
    if body.convert_plain and b.type == "methods":
        b.content = {**b.content, "generated": False}
    if body.position is not None:
        b.position = body.position
    if body.use_version:
        r = await db.get(Result, body.use_version)
        if not r or r.project_id != p.id or r.status != "complete":
            raise not_found("That version")
        audit(db, "paper.figure_updated", actor=user.id, project=p.id, target=b.id, old=b.result_id, new=r.id)
        b.result_id = r.id
        b.dismissed_version = None
    if body.keep is not None:
        b.dismissed_version = body.keep
    b.updated_by, b.updated_at = user.id, datetime.now(UTC)
    await db.commit()
    broker.publish(p.id, {"type": "paper_changed", "block": b.id})
    return await block_out(db, b, {user.id: user})


@router.delete("/projects/{project_id}/paper/blocks/{bid}", status_code=204)
async def delete_block(bid: str, pm: AsEditor, user: CurrentUser, db: Db):
    p, _ = pm
    b = await _block(db, p.id, bid)
    if _locked_by_other(b, user.id):
        raise ApiError(423, "locked", "Another member is editing this block.")
    await db.delete(b)
    audit(db, "paper.block_deleted", actor=user.id, project=p.id, target=bid)
    await db.commit()
    broker.publish(p.id, {"type": "paper_changed"})


def _text(b: dict) -> str:
    c = b.get("content") or {}
    if b["type"] == "methods":
        return " ".join(s["text"] for s in c.get("sentences", []))
    return c.get("text", "")


def credits(blocks: list[dict]) -> list[str]:
    return sorted({lic["attribution"] for b in blocks if b.get("evidence") for lic in b["evidence"].get("licences", [])})


@router.get("/projects/{project_id}/paper/export")
async def export_paper(pm: AsViewer, db: Db, format: str = "markdown", evidence: bool = True):
    """WS-11.g: Markdown with figures (ZIP). Data credits are always included (R-19). The PDF is
    printed from the Paper focus view."""
    p, _ = pm
    paper = await get_paper(pm, db)
    lines = [f"# {paper['title']}", "", ", ".join(paper["authors"]), ""]
    zbuf = io.BytesIO()
    z = zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED)
    attributions: set[str] = set()
    for b in paper["blocks"]:
        t, c = b["type"], b["content"] or {}
        if t == "heading":
            lines += [f"{'#' * (int(c.get('level', 2)))} {c.get('text', '')}", ""]
        elif t in ("paragraph", "methods"):
            lines += [_text(b), ""]
        elif t == "list":
            lines += [f"- {x}" for x in (c.get("items") or [c.get("text", "")])] + [""]
        elif t == "quote":
            lines += [f"> {c.get('text', '')}", ""]
        elif t == "reference":
            lines += [f"[{c.get('label', 'ref')}] {c.get('text', '')}", ""]
        elif t == "divider":
            lines += ["---", ""]
        elif t in ("figure", "table") and b["figure"]:
            f = b["figure"]
            r = await db.get(Result, f["id"])
            for lic in (r.evidence or {}).get("licences", []):
                attributions.add(lic["attribution"])
            if t == "figure":
                from icurus.api.routes.share import render_preview

                key = render_preview(r, p.id, f"paper-{b['id']}")
                if key:
                    z.writestr(f"figures/figure-{c.get('number', 1)}-{r.id}.png", store().get_bytes(key))
                lines += [f"![Figure {c.get('number', 1)}](figures/figure-{c.get('number', 1)}-{r.id}.png)", "", f"*Figure {c.get('number', 1)}. {r.title} after checks, version {r.version}. Grade {r.grade} (provisional). {c.get('caption', '')}*", ""]
            else:
                v = r.values or {}
                lines += ["| Quantity | Value |", "|---|---|", f"| After checks | {v.get('after_checks_km2', 0):.2f} km² |", f"| Before checks | {v.get('before_checks_km2', 0):.2f} km² |", f"| No valid data | {v.get('no_valid_data_km2', 0):.2f} km² |", f"| Grade | {r.grade} (provisional) |", ""]
            if evidence:
                lines += [f"Evidence for {r.id}: " + "; ".join(f"{ch['id']} {ch['status']}" for ch in r.checks), ""]
    lines += ["## Data credits", ""] + [f"- {a}" for a in sorted(attributions) or ["No external data."]]
    md = "\n".join(lines)
    z.writestr("paper.md", md)
    z.close()
    slug = re.sub(r"[^a-z0-9]+", "-", paper["title"].lower()).strip("-")
    return Response(zbuf.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{slug}.zip"'})


async def freeze_paper(db, p: Project) -> dict:
    """A Paper Snapshot: the blocks and their figures as they are now (C-20)."""
    from icurus.api.routes.share import freeze_result

    blocks = await _blocks(db, p.id)
    out = []
    for b in blocks:
        item = {"type": b.type, "content": b.content, "result": None}
        if b.result_id:
            r = await db.get(Result, b.result_id)
            if r:
                item["result"] = await freeze_result(db, p, r)
        out.append(item)
    authors = sorted({u.name for u in (await db.scalars(select(User).where(User.id.in_({b.updated_by for b in blocks if b.updated_by})))).all()}) if blocks else []
    return json.loads(json.dumps({"title": (p.settings or {}).get("paper_title") or p.name, "authors": authors, "blocks": out, "project": {"name": p.name, "demo": p.demo}}, default=str))
