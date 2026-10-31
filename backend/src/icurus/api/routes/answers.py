"""Answers, findings, the selection trace, visuals, re-runs, cancel and export (ICU-BE-003 p. 57
Table 35)."""

from __future__ import annotations

import io
import json
from typing import Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel, field_validator
from sqlalchemy import delete as sql_delete
from sqlalchemy import select, update

from icurus.api.deps import AsEditor, AsViewer, CurrentUser, Db, answer_in_scope
from icurus.core.audit import audit
from icurus.core.errors import ApiError, forbidden, not_found
from icurus.core.events import broker
from icurus.db.base import now
from icurus.db.models import (
    Answer,
    Intent,
    Layer,
    Membership,
    Message,
    Project,
    Result,
    Role,
    SelectionTrace,
    Task,
    TaskGraph,
    Thread,
    Visual,
)
from icurus.db.models import Finding as FindingRow
from icurus.findings.model import Finding

router = APIRouter(tags=["answers"])


async def _answer(db: Db, pm: tuple[Project, Membership], aid: str) -> Answer:
    a = await db.get(Answer, aid)
    if not a:
        raise not_found("This answer")
    if a.id.startswith("an_showcase_"):
        return a
    if not answer_in_scope(a, *pm):
        raise not_found("This answer")
    return a


TERMINAL = ("complete", "failed", "cancelled")


def answer_out(a: Answer) -> dict:
    return {"id": a.id, "thread_id": a.thread_id, "message_id": a.message_id, "mode": a.mode, "requested_mode": a.requested_mode or a.mode, "status": a.status, "error_code": (a.error or {}).get("code"), "headline": a.headline, "grade": a.grade, "version": a.version, "parent_id": a.parent_id, "created_at": a.created_at, "document": a.document}


async def _findings(db: Db, aid: str) -> list[Finding]:
    rows = (await db.scalars(select(FindingRow).where(FindingRow.answer_id == aid))).all()
    return sorted((Finding.from_row(r) for r in rows), key=lambda f: -f.importance)


@router.get("/projects/{project_id}/answers/{aid}")
async def get_answer(aid: str, pm: AsViewer, db: Db):
    """The answer document with its blocks, visuals and trust."""
    a = await _answer(db, pm, aid)
    vis = (await db.scalars(select(Visual).where(Visual.answer_id == aid))).all()
    return {**answer_out(a), "visuals": {v.id: v.spec for v in vis}, "tasks": await _tasks(db, aid)}


async def _tasks(db: Db, aid: str) -> list[dict]:
    """The tasks recorded so far, so a page reloaded during a run shows them again."""
    from icurus.capabilities.registry import registry

    rows = (await db.scalars(select(Task).join(TaskGraph, Task.graph_id == TaskGraph.id).where(TaskGraph.answer_id == aid).order_by(Task.created_at))).all()
    reg, out = registry(), []
    for t in rows:
        cap = reg.by_id(t.capability_id)
        out.append({"id": (t.timings or {}).get("plan_task", t.id), "title": cap.title if cap else t.capability_id, "host": t.host, "state": "done" if t.status == "succeeded" else "failed" if t.status == "failed" else "running", "cached": bool((t.timings or {}).get("cached"))})
    return out


@router.get("/projects/{project_id}/answers/{aid}/findings")
async def get_findings(aid: str, pm: AsViewer, db: Db):
    await _answer(db, pm, aid)
    return [f.model_dump(mode="json") for f in await _findings(db, aid)]


@router.get("/projects/{project_id}/answers/{aid}/trace")
async def get_trace(aid: str, pm: AsViewer, db: Db):
    """Intent, candidates with scores, choices and rejected chains: "Why these tools"."""
    await _answer(db, pm, aid)
    t = await db.scalar(select(SelectionTrace).where(SelectionTrace.answer_id == aid).order_by(SelectionTrace.created_at.desc()))
    i = await db.scalar(select(Intent).where(Intent.answer_id == aid).order_by(Intent.created_at.desc()))
    if t is None:
        raise not_found("This answer's trace")
    return {"intent": i.intent if i else None, "candidates": t.candidates, "choice": t.choice, "rejected": t.rejected}


async def _visual(db: Db, pm: tuple[Project, Membership], vid: str) -> Visual:
    v = await db.get(Visual, vid)
    if not v or not answer_in_scope(await db.get(Answer, v.answer_id), *pm):
        raise not_found("This visual")
    return v


@router.get("/projects/{project_id}/visuals/{vid}")
async def get_visual(vid: str, pm: AsViewer, db: Db):
    """The visual spec with its data table."""
    return (await _visual(db, pm, vid)).spec


@router.get("/projects/{project_id}/visuals/{vid}/image.png")
async def visual_png(vid: str, pm: AsViewer, db: Db):
    """Static rendering for the Paper, exports and Snapshots."""
    from icurus.viz.spec import VisualSpec
    from icurus.viz.static import render

    v = await _visual(db, pm, vid)
    return Response(render(VisualSpec.model_validate(v.spec)), media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


class RerunIn(BaseModel):
    mode: Literal["basic", "base", "mild", "deep"] | None = None
    assumptions: list[str] = []

    @field_validator("mode")
    @classmethod
    def _mode(cls, v: str | None) -> str | None:
        return "base" if v == "basic" else v


def _spawn(coro) -> None:
    from icurus.api.routes.threads import _spawn as spawn

    spawn(coro)


async def start_answer(db: Db, a: Answer, project_id: str, user_id: str, mode: str, confirmed: bool, parent: str | None, overrides: dict | None = None, new_row: bool = True) -> Answer:
    """Runs (or re-runs) an answer from its stored request. Each run gets its own reply in the
    Thread. An answer waiting for the user starts once: pressing Run twice is refused, not run twice."""
    from icurus.conversation import quota
    from icurus.conversation.service import AskRequest, Deps, answer
    from icurus.llm.gateway import gateway
    from icurus.orchestrator.service import add_message

    req = (a.document or {}).get("request")
    if not req:
        raise ApiError(409, "no_request", "This answer has no stored question to run again.")
    target = a
    if new_row:
        await quota.check(db, user_id, mode)
        target = Answer(project_id=a.project_id, thread_id=a.thread_id, message_id=a.message_id, mode=mode, requested_mode=mode, status="queued", created_by=user_id, parent_id=parent, version=a.version + 1)
        db.add(target)
        await db.commit()
    else:
        claimed = await db.execute(update(Answer).where(Answer.id == a.id, Answer.status == "waiting_review").values(status="queued"))
        if not claimed.rowcount:
            await db.rollback()
            raise ApiError(409, "already_started", "This answer has already started.")
        await db.commit()
    t = await db.get(Thread, a.thread_id)
    reply = await add_message(db, t, "assistant", "answer", "", {"answer_id": target.id, "mode": mode, "status": "queued"})
    ask = AskRequest(project_id, a.thread_id, user_id, req["question"], mode, req.get("message_id"), req.get("tz", "UTC"), confirmed, target.id, req.get("targets", []), overrides if overrides is not None else req.get("overrides", {}), parent, reply.id)
    try:
        g = gateway()
    except Exception:  # noqa: BLE001 - the service fails the answer with the reason
        g = None
    _spawn(answer(ask, Deps(gateway=g)))
    return target


@router.post("/projects/{project_id}/answers/{aid}/rerun", status_code=202)
async def rerun(aid: str, body: RerunIn, pm: AsEditor, user: CurrentUser, db: Db):
    """Re-run with another mode or changed assumptions; a new version whose parent is this one."""
    a = await _answer(db, pm, aid)
    if a.status not in TERMINAL:
        raise ApiError(409, "still_running", "This answer has not finished yet.")
    if body.assumptions:
        a.document = {**(a.document or {}), "request": {**a.document["request"], "question": a.document["request"]["question"] + " Assume: " + "; ".join(body.assumptions)}}
    new = await start_answer(db, a, pm[0].id, user.id, body.mode or a.mode, True, a.id)
    return {"answer_id": new.id, "status": "queued", "version": new.version}


@router.post("/projects/{project_id}/answers/{aid}/cancel", status_code=202)
async def cancel(aid: str, pm: AsEditor, db: Db):
    """Cancel; finished findings are kept."""
    from icurus.conversation.service import RUNNING

    a = await _answer(db, pm, aid)
    if a.status in TERMINAL:
        raise ApiError(409, "finished", "This answer has already finished.")
    if aid in RUNNING:
        RUNNING[aid].set()
    else:
        a.status = "cancelled"
        await db.commit()
        await _mark_replies(db, a, "cancelled")
    return {"status": "cancelling" if aid in RUNNING else "cancelled"}


async def _mark_replies(db: Db, a: Answer, status: str) -> None:
    """Every Thread message about this answer takes the new status, live."""
    from icurus.orchestrator.service import publish

    t = await db.get(Thread, a.thread_id)
    rows = (await db.scalars(select(Message).where(Message.thread_id == a.thread_id, Message.role == "assistant"))).all()
    for m in rows:
        if (m.data or {}).get("answer_id") == a.id:
            m.data = {**m.data, "status": status}
            await db.commit()
            await publish(db, t, m)


def _may_delete(a_owner: str | None, m: Membership) -> None:
    if a_owner != m.user_id and m.role != Role.owner:
        raise forbidden("Only the person who ran this, or an Owner, can delete it.")


@router.delete("/projects/{project_id}/answers/{aid}", status_code=204)
async def delete_answer(aid: str, pm: AsEditor, user: CurrentUser, db: Db):
    """Removes an answer and its land run from the Results. The rows stay (soft delete) so an
    audit can still see what ran; the message in the conversation says it was deleted."""
    a = await _answer(db, pm, aid)
    _may_delete(a.created_by, pm[1])
    if a.status not in (*TERMINAL, "waiting_review"):
        raise ApiError(409, "still_running", "Cancel this answer before deleting it.")
    a.deleted_at = now()
    for r in (await db.scalars(select(Result).where(Result.answer_id == aid))).all():
        r.deleted_at = a.deleted_at
        await db.execute(sql_delete(Layer).where(Layer.source == f"result:{r.id}"))
    audit(db, "answer.deleted", actor=user.id, project=pm[0].id, target=aid)
    await db.commit()
    await _mark_replies(db, a, "deleted")
    broker.publish(pm[0].id, {"type": "results_changed"})


@router.delete("/projects/{project_id}/results/{result_id}", status_code=204)
async def delete_result(result_id: str, pm: AsEditor, user: CurrentUser, db: Db):
    r = await db.get(Result, result_id)
    if not r or r.project_id != pm[0].id or r.deleted_at:
        raise not_found("This Result")
    _may_delete(r.author_id, pm[1])
    if r.status in ("queued", "running", "checking"):
        raise ApiError(409, "still_running", "Cancel this run before deleting it.")
    r.deleted_at = now()
    await db.execute(sql_delete(Layer).where(Layer.source == f"result:{r.id}"))
    audit(db, "result.deleted", actor=user.id, project=pm[0].id, target=result_id)
    await db.commit()
    broker.publish(pm[0].id, {"type": "results_changed"})


# ---------- export ----------


def _md(a: Answer, findings: list[Finding], visuals: dict[str, dict]) -> str:
    from icurus.answers.verify import substitute

    fs = {f.id: f for f in findings}
    doc = a.document or {}
    lines = [f"# {doc.get('headline') or a.headline}", ""]
    if doc.get("trust"):
        lines += [f"Grade {doc['trust']['grade']}: " + "; ".join(doc["trust"]["reasons"]), ""]
    for b in doc.get("blocks", []):
        t = b["type"]
        if t == "heading":
            lines += [f"## {b['text']}", ""]
        elif t == "paragraph":
            lines += [substitute(b["text"], fs), ""]
        elif t == "kpi_row":
            lines += [f"- {fs[i['finding']].title}: {fs[i['finding']].display.sentence}" for i in b["items"] if i["finding"] in fs] + [""]
        elif t == "visual":
            v = visuals.get(b["visual"], {})
            lines += [f"![{v.get('title', '')}](visuals/{b['visual']}.png)", f"*{v.get('accessibility', {}).get('summary', '')}*", ""]
        elif t == "method_note":
            lines += [f"Method: {b['text']}", ""]
        elif t in ("limitations", "follow_ups"):
            lines += [("## Limitations" if t == "limitations" else "## Follow-ups"), ""] + [f"- {x}" for x in b["items"]] + [""]
        elif t == "sources":
            lines += ["## Sources", ""] + [f"- {x['name']} ({x.get('licence', '')})" for x in b["items"]] + [""]
    return "\n".join(lines)


def _notebook(a: Answer, findings: list[Finding], md: str, graph: dict | None) -> dict:
    def cell(kind: str, src: str) -> dict:
        c = {"cell_type": kind, "metadata": {}, "source": src.splitlines(keepends=True)}
        if kind == "code":
            c |= {"execution_count": None, "outputs": []}
        return c

    data = json.dumps([f.model_dump(mode="json") for f in findings], indent=1)
    cells = [cell("markdown", md), cell("markdown", "## Reproduce\nThe plan below is what ran; the findings are the values shown above."), cell("code", f"plan = {json.dumps(graph or {}, indent=1)}\nplan"), cell("code", f"import json\nfindings = json.loads({data!r})\n[(f['title'], f['display']['sentence']) for f in findings]")]
    return {"nbformat": 4, "nbformat_minor": 5, "metadata": {"kernelspec": {"name": "python3", "display_name": "Python 3"}}, "cells": cells}


def _pdf(md: str, visuals: dict[str, dict]) -> bytes:
    import matplotlib

    matplotlib.use("Agg")
    import textwrap

    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages

    from icurus.viz.spec import VisualSpec
    from icurus.viz.static import render

    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        lines = [w for line in md.splitlines() if not line.startswith("![") for w in (textwrap.wrap(line.replace("**", ""), 95) or [""])]
        for start in range(0, max(1, len(lines)), 55):
            fig = plt.figure(figsize=(8.27, 11.69))
            fig.text(0.06, 0.96, "\n".join(lines[start : start + 55]), va="top", family="DejaVu Sans", fontsize=9)
            pdf.savefig(fig)
            plt.close(fig)
        for spec in visuals.values():
            img = plt.imread(io.BytesIO(render(VisualSpec.model_validate(spec))), format="png")
            fig = plt.figure(figsize=(8.27, 5))
            plt.imshow(img)
            plt.axis("off")
            pdf.savefig(fig)
            plt.close(fig)
    return buf.getvalue()


@router.get("/projects/{project_id}/answers/{aid}/export")
async def export(aid: str, pm: AsViewer, db: Db, format: Literal["md", "json", "ipynb", "pdf"] = "md"):
    a = await _answer(db, pm, aid)
    findings = await _findings(db, aid)
    visuals = {v.id: v.spec for v in (await db.scalars(select(Visual).where(Visual.answer_id == aid))).all()}
    name = f"icurus-answer-{aid}"
    if format == "json":
        trace = await db.scalar(select(SelectionTrace).where(SelectionTrace.answer_id == aid))
        body = {"answer": answer_out(a), "findings": [f.model_dump(mode="json") for f in findings], "visuals": visuals, "trace": {"candidates": trace.candidates, "choice": trace.choice, "rejected": trace.rejected} if trace else None}
        return Response(json.dumps(body, default=str, indent=1), media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{name}.json"'})
    md = _md(a, findings, visuals)
    if format == "md":
        return Response(md, media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}.md"'})
    if format == "ipynb":
        g = await db.scalar(select(TaskGraph).where(TaskGraph.answer_id == aid))
        return Response(json.dumps(_notebook(a, findings, md, g.graph if g else None), indent=1), media_type="application/x-ipynb+json", headers={"Content-Disposition": f'attachment; filename="{name}.ipynb"'})
    return Response(_pdf(md, visuals), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}.pdf"'})
