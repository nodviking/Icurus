"""Recent Results across the user's work (AC-01.b): research answers and land Results, in one list
with what each row shows. Only what this user may open is listed: Projects they belong to, their
own or shared Threads, and their own independent chats."""

from __future__ import annotations

import re
from datetime import datetime

from fastapi import APIRouter, Query
from sqlalchemy import and_, or_, select

from icurus.api.deps import CurrentUser, Db
from icurus.api.routes.projects import personal_workspace
from icurus.capabilities.registry import registry
from icurus.db.models import Answer, Intent, Membership, Project, Region, Result, SelectionTrace, Thread, Visual

router = APIRouter(tags=["me"])

STATUS = {"complete": "completed", "failed": "failed", "cancelled": "cancelled", "waiting_review": "waiting", "queued": "processing", "understanding": "processing", "planning": "processing", "running": "processing", "composing": "processing", "checking": "processing"}
DOMAIN_OF = (
    ("data.pc.", "land"), ("algo.land.", "land"),
    ("data.usgs.", "solid_earth"), ("data.fdsn.", "solid_earth"),
    ("data.swpc.", "sun"), ("data.suryabench.", "sun"),
    ("data.lunarbench.", "planetary"), ("data.robbins.", "planetary"), ("data.iau.", "planetary"),
    ("data.legacysurvey.", "astronomy"), ("data.gzdesi.", "astronomy"), ("data.simbad.", "astronomy"), ("data.gaia.", "astronomy"), ("data.mast.", "astronomy"), ("data.exoplanet_archive", "astronomy"),
    ("data.cmems.", "oceans"), ("data.openmeteo.marine", "oceans"),
    ("data.openmeteo.climate", "climate"), ("data.gml.", "climate"), ("data.gistemp.", "climate"), ("data.cpc.", "climate"), ("data.era5.", "climate"),
    ("data.openmeteo.", "atmosphere"),
)  # fmt: skip
THEME_DOMAIN = {"vegetation": "land", "water": "land", "terrain": "land", "urban": "land"}


def _plain(text: str | None, limit: int = 240) -> str:
    """One line of plain text from a Markdown answer."""
    t = re.sub(r"[*_`#>|]+", "", text or "")
    t = re.sub(r"\s+", " ", t).strip()
    return t[: limit - 1].rstrip() + "…" if len(t) > limit else t


def _domain(capability_ids: list[str]) -> str | None:
    for cid in capability_ids:
        for prefix, domain in DOMAIN_OF:
            if cid.startswith(prefix):
                return domain
    return None


def answer_item(a: Answer, thread: Thread, project: Project | None, workspace_id: str | None, capabilities: list[str], language_model: str | None, has_visual: bool) -> dict:
    doc = a.document or {}
    reg = registry()
    caps = [c for c in (reg.by_id(i) for i in capabilities) if c]
    sources = next((b.get("items", []) for b in doc.get("blocks", []) if b.get("type") == "sources"), [])
    question = (doc.get("request") or {}).get("question") or thread.title
    return {
        "id": a.id,
        "kind": "answer",
        "title": _plain(question, 160),
        "summary": _plain(a.headline),
        "domain": _domain(capabilities),
        "type": "Research answer",
        "status": STATUS.get(a.status, a.status),
        "raw_status": a.status,
        "created_at": a.created_at,
        "depth": a.mode,
        "requested_depth": a.requested_mode or a.mode,
        "models": [c.title for c in caps if c.kind == "model"],
        "language_model": language_model,
        "datasets": [s.get("name", "") for s in sources] or list(dict.fromkeys(c.title for c in caps if c.kind == "data")),
        "grade": a.grade,
        "version": a.version,
        "project": {"id": project.id, "name": project.name} if project else None,
        "workspace_id": a.project_id or workspace_id,
        "thread_id": a.thread_id,
        "result_id": doc.get("result_id"),
        "has_visual": has_visual,
        "has_map": bool(doc.get("geo")) or bool(doc.get("result_id")),
        "has_evidence": a.status == "complete" and a.mode is not None,
        "can_continue": True,
    }


def result_item(r: Result, project: Project, region_name: str | None) -> dict:
    data = [d for d in (r.evidence or {}).get("data", []) if not d.get("role")]
    used = ((r.evidence or {}).get("models") or {}).get("used", [])
    return {
        "id": r.id,
        "kind": "result",
        "title": f"{r.title}, v{r.version}",
        "summary": region_name or "",
        "domain": THEME_DOMAIN.get(r.theme, "land"),
        "type": "Land Result",
        "status": STATUS.get(r.status, r.status),
        "raw_status": r.status,
        "created_at": r.created_at,
        "depth": None,
        "requested_depth": None,
        "models": [m.get("name", "") for m in used],
        "language_model": None,
        "datasets": list(dict.fromkeys(d.get("collection_title", "") for d in data if d.get("collection_title"))),
        "grade": r.grade,
        "version": r.version,
        "project": {"id": project.id, "name": project.name} if not project.personal else None,
        "workspace_id": project.id,
        "thread_id": r.thread_id,
        "result_id": r.id,
        "has_visual": r.status == "complete",
        "has_map": r.status == "complete",
        "has_evidence": r.status == "complete",
        "can_continue": bool(r.thread_id),
        "error": (r.error or {}).get("message"),
    }


@router.get("/me/results")
async def my_results(
    user: CurrentUser,
    db: Db,
    limit: int = Query(20, ge=1, le=100),
    before: datetime | None = None,
    project: str | None = None,
):
    """Newest first. `before` is the `next` value of the previous page."""
    mine = select(Membership.project_id).join(Project).where(Membership.user_id == user.id, Project.deleted_at.is_(None))
    visible = or_(
        and_(Answer.project_id.is_(None), Answer.created_by == user.id),
        and_(Answer.project_id.in_(mine), or_(Thread.visibility == "shared", Thread.owner_id == user.id)),
    )
    q = select(Answer, Thread).join(Thread, Answer.thread_id == Thread.id).where(visible, Answer.deleted_at.is_(None))
    r = select(Result).where(Result.project_id.in_(mine), Result.deleted_at.is_(None), Result.answer_id.is_(None))
    if project:
        q, r = q.where(Answer.project_id == project), r.where(Result.project_id == project)
    if before:
        q, r = q.where(Answer.created_at < before), r.where(Result.created_at < before)
    answers = (await db.execute(q.order_by(Answer.created_at.desc()).limit(limit + 1))).all()
    results = (await db.scalars(r.order_by(Result.created_at.desc()).limit(limit + 1))).all()

    merged = sorted([*((a.created_at, "a", a, t) for a, t in answers), *((x.created_at, "r", x, None) for x in results)], key=lambda row: row[0], reverse=True)
    more = len(merged) > limit
    page = merged[:limit]
    aids = [row[2].id for row in page if row[1] == "a"]
    pids = {row[2].project_id for row in page if row[2].project_id}
    projects = {p.id: p for p in (await db.scalars(select(Project).where(Project.id.in_(pids)))).all()} if pids else {}
    regions = {x.id: x.name for x in (await db.scalars(select(Region).where(Region.id.in_({row[2].region_id for row in page if row[1] == "r" and row[2].region_id})))).all()}
    caps: dict[str, list[str]] = {}
    for t in (await db.scalars(select(SelectionTrace).where(SelectionTrace.answer_id.in_(aids)))).all() if aids else []:
        chosen = (t.choice or {}).get("chosen", {})
        extra = (t.choice or {}).get("extra_context", [])
        caps[t.answer_id] = [c for row in [*chosen.values(), *extra] for c in row.get("capabilities", [])]
    llm = dict((await db.execute(select(Intent.answer_id, Intent.model).where(Intent.answer_id.in_(aids)))).all()) if aids else {}
    with_visual = set((await db.scalars(select(Visual.answer_id).where(Visual.answer_id.in_(aids)))).all()) if aids else set()
    workspace = (await personal_workspace(db, user)).id if any(row[1] == "a" and row[2].project_id is None for row in page) else None

    items = [answer_item(row[2], row[3], projects.get(row[2].project_id), workspace, caps.get(row[2].id, []), llm.get(row[2].id), row[2].id in with_visual) if row[1] == "a" else result_item(row[2], projects[row[2].project_id], regions.get(row[2].region_id)) for row in page]
    return {"items": items, "next": page[-1][0].isoformat() if more and page else None}
