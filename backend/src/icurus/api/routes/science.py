"""Plans, runs, Results, Jobs and Layers (WS-02 to WS-07)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text

from icurus.api.deps import AsEditor, AsViewer, CurrentUser, Db
from icurus.core.audit import audit
from icurus.core.config import settings
from icurus.core.errors import ApiError, not_found
from icurus.core.ids import short_id
from icurus.core.tiles import sign
from icurus.db.models import Job, Layer, Pipeline, Region, Result, User
from icurus.engine import tools as _tools  # noqa: F401 - registers the Tools
from icurus.engine.pipeline import REGISTRY, PipelineSpec, validate
from icurus.engine.templates import THEME_DEFAULTS, QueryPlan, compile_plan, default_assumptions, estimate, plain_steps
from icurus.worker import runner

router = APIRouter(tags=["science"])


# ---------- quotas (R-11) ----------


async def units_used(db: Db, project_id: str, since: datetime) -> float:
    rows = (await db.scalars(select(Pipeline.plan).join(Result, Result.pipeline_id == Pipeline.id).where(Result.project_id == project_id, Result.created_at >= since, Result.status != "cancelled"))).all()
    return float(sum((p or {}).get("estimate", {}).get("compute_units", 0) for p in rows))


async def quota(db: Db, project_id: str) -> dict:
    s = settings()
    start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    used = await units_used(db, project_id, start)
    return {"period_start": start, "used_units": round(used, 1), "limit_units": s.project_quota_units, "confirm_above_units": s.run_confirm_units, "hard_limit_units": s.run_hard_limit_units, "max_region_km2": s.max_region_km2}


# ---------- plans ----------


class PlanIn(BaseModel):
    plan: QueryPlan
    thread_id: str | None = None


async def _region_for(db: Db, project_id: str, plan: QueryPlan) -> Region:
    rid = plan.region.ref.split(":", 1)[-1]
    r = await db.get(Region, rid)
    if not r or r.project_id != project_id or r.deleted_at:
        raise ApiError(422, "plan_invalid", "The plan's Region does not exist in this Project.")
    return r


async def plan_view(db: Db, pl: Pipeline) -> dict:
    spec = PipelineSpec.model_validate(pl.spec)
    q = await quota(db, pl.project_id)
    est = pl.plan.get("estimate", {})
    return {
        "id": pl.id,
        "lineage": pl.lineage,
        "version": pl.version,
        "parent_id": pl.parent_id,
        "status": pl.status,
        "plan": pl.plan,
        "summary": spec.summary,
        "steps": plain_steps(spec),
        "spec": pl.spec,
        "assumptions": pl.plan.get("assumptions", []),
        "estimate": est,
        "problems": validate(spec),
        "needs_confirmation": est.get("compute_units", 0) > q["confirm_above_units"] or q["used_units"] + est.get("compute_units", 0) > q["limit_units"],
        "blocked": est.get("compute_units", 0) > q["hard_limit_units"],
        "quota": q,
        "thread_id": pl.thread_id,
        "created_at": pl.created_at,
    }


async def formulas_for(db: Db, project_id: str, user_id: str, plan: QueryPlan) -> dict[str, dict]:
    """The formula Tool a plan names, if any. R-12: someone else's Tool needs a passed Benchmark on
    the current engine; the author may use their own Tool privately at once."""
    from icurus.db.models import FormulaTool
    from icurus.engine.version import ENGINE_VERSION

    idx = plan.measure.index
    if not idx.startswith("formula:"):
        return {}
    f = await db.get(FormulaTool, idx.split(":", 1)[1])
    if not f or f.project_id != project_id or f.deleted_at:
        raise ApiError(422, "plan_invalid", "That formula Tool does not exist in this Project.")
    if f.author_id != user_id:
        br = f.benchmark_result or {}
        if f.scope != "project" or br.get("status") != "passed" or br.get("engine") != ENGINE_VERSION:
            raise ApiError(422, "benchmark_required", f"{f.name} can be used by others only after its Benchmark passes on engine {ENGINE_VERSION}.")
    return {f.id: {"id": f.id, "version": f.version, "name": f.name, "expression": f.expression, "constants": f.constants, "inputs": f.inputs}}


async def create_plan(db: Db, project_id: str, user_id: str, plan: QueryPlan, thread_id: str | None = None, parent: Pipeline | None = None, spec: PipelineSpec | None = None) -> Pipeline:
    region = await _region_for(db, project_id, plan)
    if region.area_km2 > settings().max_region_km2:
        raise ApiError(422, "region_too_large", f"This Region is {region.area_km2:,.0f} km², larger than the limit of {settings().max_region_km2:,.0f} km² per run. Draw a smaller Region or split it into tiles.".replace(",", " "))
    try:
        spec = spec or compile_plan(plan, await formulas_for(db, project_id, user_id, plan))
    except ValueError as e:
        raise ApiError(422, "plan_invalid", str(e)) from e
    pdict = plan.model_dump()
    pdict["assumptions"] = default_assumptions(plan)
    pdict["estimate"] = estimate(spec, region.area_km2)
    pdict["region_name"] = region.name
    pdict["title"] = plan.title or THEME_DEFAULTS[plan.theme]["title"]
    if parent:
        lineage, version = parent.lineage, (await db.scalar(select(func.max(Pipeline.version)).where(Pipeline.lineage == parent.lineage))) + 1
    else:
        lineage, version = short_id("pl", 5), 1
    pl = Pipeline(id=f"{lineage}.v{version}", lineage=lineage, version=version, parent_id=parent.id if parent else None, project_id=project_id, status="draft", spec=spec.model_dump(), plan=pdict, author_id=user_id, thread_id=thread_id)
    db.add(pl)
    await db.flush()
    return pl


@router.post("/projects/{project_id}/plans", status_code=201)
async def post_plan(body: PlanIn, pm: AsEditor, user: CurrentUser, db: Db):
    p, _ = pm
    pl = await create_plan(db, p.id, user.id, body.plan, body.thread_id)
    await db.commit()
    return await plan_view(db, pl)


async def _pipeline(db: Db, project_id: str, pid: str) -> Pipeline:
    pl = await db.get(Pipeline, pid)
    if not pl or pl.project_id != project_id:
        raise not_found("This Pipeline")
    return pl


async def _answer_graph(db: Db, pm: tuple, plan_id: str):
    """An answer's task graph (ICU-BE-003 API-092 to API-094), or None for a land Pipeline."""
    from icurus.api.deps import answer_in_scope
    from icurus.db.models import Answer, TaskGraph

    g = await db.get(TaskGraph, plan_id)
    if g is None:
        return None, None
    a = await db.get(Answer, g.answer_id)
    if not answer_in_scope(a, *pm):
        raise not_found("This plan")
    return g, a


async def graph_view(db: Db, g, a) -> dict:
    from icurus.db.models import SelectionTrace

    t = await db.scalar(select(SelectionTrace).where(SelectionTrace.answer_id == a.id).order_by(SelectionTrace.created_at.desc()))
    chosen = (t.choice or {}).get("chosen", {}) if t else {}
    return {"id": g.id, "kind": "task_graph", "answer_id": a.id, "mode": a.mode, "status": g.status, "graph": g.graph, "budget": g.budget, "reasons": {k: v.get("reason", "") for k, v in chosen.items()}, "candidates": t.candidates if t else [], "edits": (a.document or {}).get("request", {}).get("overrides", {})}


@router.get("/projects/{project_id}/plans/{pipeline_id}")
async def get_plan(pipeline_id: str, pm: AsViewer, db: Db):
    g, a = await _answer_graph(db, pm, pipeline_id)
    if g is not None:
        return await graph_view(db, g, a)
    return await plan_view(db, await _pipeline(db, pm[0].id, pipeline_id))


class PlanPatch(BaseModel):
    """Change an assumption (T3) or edit steps (T9). Editing an executed Pipeline creates a new
    version whose parent is the old one (ICU-VIS-001 §6.4)."""

    plan: dict | None = None
    steps: list[dict] | None = None
    # an answer's task graph: swap an ask's chain for another candidate from the trace (API-093)
    choice: dict[str, str] | None = None


@router.patch("/projects/{project_id}/plans/{pipeline_id}")
async def patch_plan(pipeline_id: str, body: PlanPatch, pm: AsEditor, user: CurrentUser, db: Db):
    p, _ = pm
    g, a = await _answer_graph(db, pm, pipeline_id)
    if g is not None:
        req = (a.document or {}).get("request") or {}
        over = req.get("overrides", {})
        a.document = {**a.document, "request": {**req, "overrides": {**over, "choice": {**over.get("choice", {}), **(body.choice or {})}}}}
        await db.commit()
        return await graph_view(db, g, a)
    pl = await _pipeline(db, p.id, pipeline_id)
    base = {k: v for k, v in pl.plan.items() if k in QueryPlan.model_fields}
    if body.plan:
        _deep_merge(base, body.plan)
    try:
        plan = QueryPlan.model_validate(base)
    except Exception as e:
        raise ApiError(422, "plan_invalid", f"That change is not valid: {e}") from e
    spec = None
    if body.steps is not None:
        spec = PipelineSpec.model_validate({**pl.spec, "steps": body.steps})
    else:
        spec = compile_plan(plan, await formulas_for(db, p.id, user.id, plan))
    if pl.status == "draft":
        region = await _region_for(db, p.id, plan)
        pl.plan = {**plan.model_dump(), "assumptions": default_assumptions(plan), "estimate": estimate(spec, region.area_km2), "region_name": region.name, "title": plan.title or THEME_DEFAULTS[plan.theme]["title"]}
        pl.spec = spec.model_dump()
        out = pl
    else:
        out = await create_plan(db, p.id, user.id, plan, pl.thread_id, parent=pl, spec=spec)
    await db.commit()
    return await plan_view(db, out)


def _deep_merge(a: dict, b: dict) -> None:
    for k, v in b.items():
        if isinstance(v, dict) and isinstance(a.get(k), dict):
            _deep_merge(a[k], v)
        else:
            a[k] = v


class RunIn(BaseModel):
    confirm_cost: bool = False


@router.post("/projects/{project_id}/plans/{pipeline_id}/run", status_code=202)
async def run_plan(pipeline_id: str, body: RunIn, pm: AsEditor, user: CurrentUser, db: Db):
    p, _ = pm
    g, a = await _answer_graph(db, pm, pipeline_id)
    if g is not None:  # Deep plans run on Run; Base and Mild run by themselves (API-094)
        from icurus.api.routes.answers import start_answer

        await start_answer(db, a, p.id, user.id, a.mode, True, None, new_row=False)
        return {"answer_id": a.id, "status": "running"}
    pl = await _pipeline(db, p.id, pipeline_id)
    view = await plan_view(db, pl)
    if view["problems"]:
        raise ApiError(422, "plan_invalid", "The plan does not pass validation and was not run.", view["problems"])
    if view["blocked"]:
        raise ApiError(402, "quota_hard_limit", f"This run needs {view['estimate']['compute_units']} units, above the hard limit of {view['quota']['hard_limit_units']} per run. Use a smaller Region.")
    if view["needs_confirmation"] and not body.confirm_cost:
        raise ApiError(409, "confirm_cost", "This run is larger than usual. Confirm the cost to run it.", {"estimate": view["estimate"], "quota": view["quota"]})
    if pl.status == "executed":
        # re-running an executed Pipeline runs it again as is, under a new Result version of the same lineage
        pass
    pl.status = "approved"
    plan = pl.plan
    # one Result lineage per Pipeline lineage: version n of the Pipeline gives Result version n (R-1)
    first = await db.scalar(select(Result).where(Result.pipeline_id.like(f"{pl.lineage}.v%")).order_by(Result.version))
    lineage = first.lineage if first else short_id("r", 5)
    version = (await db.scalar(select(func.max(Result.version)).where(Result.lineage == lineage)) or 0) + 1
    res = Result(id=f"{lineage}.v{version}", execution_mode="real",lineage=lineage, version=version, project_id=p.id, pipeline_id=pl.id, region_id=plan["region"]["ref"].split(":", 1)[-1], title=plan.get("title") or "Result", theme=plan.get("theme", "vegetation"), status="queued", author_id=user.id, thread_id=pl.thread_id, demo=p.demo)
    job = Job(project_id=p.id, result_id=res.id, title=f"{res.title}, v{version}", created_by=user.id)
    db.add_all([res, job])
    audit(db, "run.started", actor=user.id, project=p.id, target=res.id, pipeline=pl.id, units=view["estimate"].get("compute_units"))
    await db.commit()
    from icurus.orchestrator.service import on_run_started

    await on_run_started(db, pl, res.id, job.id)
    await runner.enqueue(job.id)
    return {"result_id": res.id, "job_id": job.id}


# ---------- results ----------


def layer_url(project_id: str, key: str) -> str:
    return f"/tiles/{project_id}/{{z}}/{{x}}/{{y}}.png?key={key}&sig={sign(key)}"


def result_out(r: Result, full: bool = False, author: User | None = None) -> dict:
    v = r.values or {}
    layers = [{**lay, "url": layer_url(r.project_id, lay["key"])} for lay in (r.outputs or {}).get("layers", [])]
    out = {
        "id": r.id,
        "preview_url": preview_url(r.project_id, r.id) if r.status == "complete" else None,
        "lineage": r.lineage,
        "version": r.version,
        "title": r.title,
        "theme": r.theme,
        "status": r.status,
        "grade": r.grade,
        "region_id": r.region_id,
        "pipeline_id": r.pipeline_id,
        "thread_id": r.thread_id,
        "demo": r.demo,
        "created_at": r.created_at,
        "finished_at": r.finished_at,
        "author": {"id": author.id, "name": author.name, "initials": author.initials} if author else None,
        "after_checks_km2": v.get("after_checks_km2"),
        "before_checks_km2": v.get("before_checks_km2"),
        "no_valid_data_km2": v.get("no_valid_data_km2"),
        "sensor": next((d.get("collection_title") for d in (r.evidence or {}).get("data", []) if d.get("role") is None), None),
        "period": _period(r),
        "error": r.error,
        "layers": layers,
    }
    if full:
        slider = {k: {**lay, "url": layer_url(r.project_id, lay["key"])} for k, lay in ((r.outputs or {}).get("slider") or {}).items()}
        out.update({"values": v, "checks": r.checks, "reasons": r.reasons, "evidence": r.evidence, "execution": r.execution, "outputs": {**(r.outputs or {}), "layers": layers, "slider": slider}})
    return out


def _period(r: Result) -> str | None:
    dates = [d.get("date") for d in (r.evidence or {}).get("data", []) if d.get("role") is None and d.get("date")]
    if len(dates) >= 2:
        return f"{min(dates)[:4]} to {max(dates)[:4]}"
    return None


@router.get("/projects/{project_id}/results")
async def list_results(pm: AsViewer, db: Db):
    p, _ = pm
    rows = (await db.scalars(select(Result).where(Result.project_id == p.id, Result.deleted_at.is_(None)).order_by(Result.created_at.desc()))).all()
    users = {u.id: u for u in (await db.scalars(select(User).where(User.id.in_({r.author_id for r in rows if r.author_id})))).all()}
    latest = {}
    for r in rows:
        latest.setdefault(r.lineage, r.version)
    out = [{**result_out(r, author=users.get(r.author_id)), "kind": "result", "newer_version": latest[r.lineage] if latest[r.lineage] > r.version else None} for r in rows]
    # answers next to land Results, from the results_unified view (API-095)
    ans = (await db.execute(text("SELECT id, title, mode, grade, status, created_at, thread_id, domain_tags FROM results_unified WHERE project_id = :p AND kind = 'answer' ORDER BY created_at DESC"), {"p": p.scope or ""})).all()
    out += [{"id": a.id, "kind": "answer", "title": a.title, "mode": a.mode, "grade": a.grade, "status": a.status, "created_at": a.created_at, "thread_id": a.thread_id, "domain_tags": a.domain_tags} for a in ans]
    return sorted(out, key=lambda x: x["created_at"], reverse=True)


@router.get("/projects/{project_id}/results/{result_id}")
async def get_result(result_id: str, pm: AsViewer, db: Db):
    p, _ = pm
    r = await db.get(Result, result_id)
    if r is None:  # an answer (API-096)
        from icurus.api.routes.answers import get_answer

        return {**await get_answer(result_id, pm, db), "kind": "answer"}
    if r.project_id != p.id:
        raise not_found("This Result")
    author = await db.get(User, r.author_id) if r.author_id else None
    versions = (await db.scalars(select(Result).where(Result.lineage == r.lineage).order_by(Result.version.desc()))).all()
    region = await db.get(Region, r.region_id) if r.region_id else None
    out = result_out(r, full=True, author=author)
    out["versions"] = [{"id": x.id, "version": x.version, "grade": x.grade, "status": x.status, "created_at": x.created_at, "after_checks_km2": (x.values or {}).get("after_checks_km2"), "pipeline_id": x.pipeline_id} for x in versions]
    out["region"] = {"id": region.id, "name": region.name, "geometry": region.geometry, "bbox": region.bbox, "area_km2": region.area_km2, "deleted": region.deleted_at is not None} if region else None
    out["pipeline"] = await plan_view(db, await db.get(Pipeline, r.pipeline_id))
    return out


# ---------- jobs ----------


def job_out(j: Job) -> dict:
    return {"id": j.id, "result_id": j.result_id, "title": j.title, "status": j.status, "progress": j.progress, "created_at": j.created_at, "started_at": j.started_at, "finished_at": j.finished_at, "log": j.log}


@router.get("/projects/{project_id}/jobs")
async def list_jobs(pm: AsViewer, db: Db):
    p, _ = pm
    since = datetime.now(UTC) - timedelta(days=2)
    rows = (await db.scalars(select(Job).where(Job.project_id == p.id, Job.created_at >= since).order_by(Job.created_at.desc()).limit(30))).all()
    return [job_out(j) for j in rows]


@router.post("/projects/{project_id}/jobs/{job_id}/cancel", status_code=202)
async def cancel_job(job_id: str, pm: AsViewer, user: CurrentUser, db: Db):
    """A running job can be cancelled by its author or an Owner (ICU-VIS-001 §5.3)."""
    p, m = pm
    j = await db.get(Job, job_id)
    if not j or j.project_id != p.id:
        raise not_found("This job")
    if j.created_by != user.id and m.role.value != "owner":
        raise ApiError(403, "role", "Only the person who started the run, or an Owner, can cancel it.")
    if j.status in ("done", "failed", "cancelled"):
        return {"status": j.status}
    if not runner.cancel(j.id) and j.status == "queued":
        j.status = "cancelled"
        r = await db.get(Result, j.result_id)
        r.status = "cancelled"
        await db.commit()
    audit(db, "run.cancelled", actor=user.id, project=p.id, target=j.result_id)
    await db.commit()
    return {"status": "cancelling"}


@router.get("/projects/{project_id}/quota")
async def get_quota(pm: AsViewer, db: Db):
    return await quota(db, pm[0].id)


# ---------- layers ----------


def layer_out(lay: Layer) -> dict:
    if lay.kind == "catalogue":
        from icurus.api.routes.catalogue import scene_layer_url

        url = scene_layer_url(lay.project_id, lay.source, lay.style.get("mode", "true"))
    else:
        url = layer_url(lay.project_id, lay.object_key) if lay.object_key else None
    return {"id": lay.id, "name": lay.name, "kind": lay.kind, "source": lay.source, "style": lay.style, "time": lay.time, "order": lay.order, "url": url}


@router.get("/projects/{project_id}/layers")
async def list_layers(pm: AsViewer, db: Db):
    p, _ = pm
    rows = (await db.scalars(select(Layer).where(Layer.project_id == p.id).order_by(Layer.order.desc()))).all()
    return [layer_out(x) for x in rows]


class LayerPatch(BaseModel):
    style: dict | None = None
    order: int | None = None
    name: str | None = Field(None, min_length=1, max_length=160)


@router.patch("/projects/{project_id}/layers/{layer_id}")
async def patch_layer(layer_id: str, body: LayerPatch, pm: AsEditor, db: Db):
    """Style is shared with the Project (IA-P7)."""
    p, _ = pm
    lay = await db.get(Layer, layer_id)
    if not lay or lay.project_id != p.id:
        raise not_found("This Layer")
    if body.style is not None:
        lay.style = {**lay.style, **body.style}
    if body.order is not None:
        lay.order = body.order
    if body.name:
        lay.name = body.name
    await db.commit()
    return layer_out(lay)


@router.get("/tools")
async def list_tools(user: CurrentUser):
    return [t.describe() for t in REGISTRY.values()]


# ---------- export (WS-03.i) ----------


@router.get("/projects/{project_id}/results/{result_id}/export")
async def export_result(result_id: str, format: str, pm: AsViewer, db: Db):
    """Every export carries the version in its file name, the grade with reasons and the data
    attributions (R-7, R-19)."""
    import csv
    import io
    import json as _json
    import re

    from fastapi.responses import Response

    from icurus.core.storage import store

    p, _ = pm
    r = await db.get(Result, result_id)
    if not r or r.project_id != p.id:
        raise not_found("This Result")
    if r.status != "complete":
        raise ApiError(409, "not_complete", "Only a complete Result can be exported.")
    slug = re.sub(r"[^a-z0-9]+", "-", r.title.lower()).strip("-")
    base = f"{slug}-{r.id}"
    attribution = "; ".join(sorted({x["attribution"] for x in (r.evidence or {}).get("licences", [])}))
    grade = {"grade": r.grade, "provisional": True, "reasons": r.reasons}

    def file(content: bytes | str, name: str, mime: str) -> Response:
        return Response(content, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{name}"'})

    if format == "json":
        body = {"result": r.id, "version": r.version, "title": r.title, **grade, "values": r.values, "checks": r.checks, "evidence": r.evidence, "attribution": attribution}
        return file(_json.dumps(body, indent=2, default=str), f"{base}.json", "application/json")
    if format == "csv":
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["ICURUS Result", r.id, r.title, f"version {r.version}"])
        w.writerow(["Grade (provisional)", r.grade])
        for why in r.reasons.get("why_not_a", []):
            w.writerow(["Why not A", why.get("check"), why.get("reason")])
        w.writerow([])
        w.writerow(["Quantity", "Value", "Unit"])
        v = r.values
        for key in ("before_checks_km2", "after_checks_km2", "explained_by_checks_km2", "opposite_km2", "stable_km2", "no_valid_data_km2", "region_km2", "coverage", "confounded_share"):
            w.writerow([key, v.get(key), "km2" if key.endswith("km2") else "share"])
        for cid, km2 in (v.get("explained_by_check_km2") or {}).items():
            w.writerow([f"explained_by_{cid}_km2", km2, "km2"])
        w.writerow([])
        w.writerow(["Check", "Status", "Affected share", "Reason"])
        for c in r.checks:
            w.writerow([c["id"], c["status"], c.get("affected_share"), c["reason"]])
        w.writerow([])
        w.writerow(["Attribution", attribution])
        return file(out.getvalue(), f"{base}.csv", "text/csv")
    if format == "pipeline":
        return file(_json.dumps((r.evidence or {}).get("reproduce", {}).get("json", {}), indent=2), f"{base}-pipeline.json", "application/json")
    if format == "python":
        return file((r.evidence or {}).get("reproduce", {}).get("python", ""), f"{base}.py", "text/x-python")
    if format == "geotiff":
        import rasterio

        key = next((lay["key"] for lay in (r.outputs or {}).get("layers", []) if lay["kind"] == "result"), None)
        if not key:
            raise not_found("The map of this Result")
        src_path = store().local_path(key)
        with rasterio.open(src_path) as src:
            prof = src.profile
            data_ = src.read()
        prof.update(driver="GTiff")
        mem = io.BytesIO()
        with rasterio.MemoryFile() as mf:
            with mf.open(**prof) as dst:
                dst.write(data_)
                dst.update_tags(ICURUS_RESULT=r.id, ICURUS_VERSION=str(r.version), ICURUS_GRADE=f"{r.grade} (provisional)", ICURUS_REASONS=_json.dumps(r.reasons.get("why_not_a", [])), ATTRIBUTION=attribution, CLASSES="1 change after checks; 2 explained by checks; 3 opposite change")
            mem.write(mf.read())
        return file(mem.getvalue(), f"{base}.tif", "image/tiff")
    raise ApiError(422, "invalid", "Unknown export format.")


class AssumptionIn(BaseModel):
    field: str = Field(pattern="^(buffer_km|max_cloud|measure.threshold|season)$")
    value: float | str


@router.post("/projects/{project_id}/plans/{pipeline_id}/assumption")
async def change_assumption(pipeline_id: str, body: AssumptionIn, pm: AsEditor, user: CurrentUser, db: Db):
    """WS-02.f: change one assumption. The plan is rewritten as a draft (a new version if it already
    ran) and the change is recorded as an assumption "set by you" (R-3)."""
    from shapely.geometry import shape as _shape

    from icurus.engine.geo import buffer_km as _buffer
    from icurus.engine.geo import geodesic_area_km2 as _area
    from icurus.orchestrator.service import default_season, window

    p, _ = pm
    pl = await _pipeline(db, p.id, pipeline_id)
    base = {k: v for k, v in pl.plan.items() if k in QueryPlan.model_fields}
    assumptions = [a for a in base.get("assumptions", []) if a.get("field") != body.field]
    old = next((a for a in base.get("assumptions", []) if a.get("field") == body.field), {})
    if body.field == "buffer_km":
        km = float(body.value)
        src_id = old.get("base_region") or base["region"]["ref"].split(":", 1)[1]
        src = await db.get(Region, src_id)
        if not src or src.project_id != p.id:
            raise ApiError(422, "plan_invalid", "The place behind this Region no longer exists.")
        if km > 0:
            geom = _buffer(src.geometry, km)
            r = Region(project_id=p.id, name=f"{src.name}, {km:g} km buffer", geometry=geom, bbox=list(_shape(geom).bounds), area_km2=_area(geom), source="buffer", source_detail=f"Buffer of {km:g} km around {src.name}", parent_id=src.id, created_by=user.id)
            db.add(r)
            await db.flush()
            text = f"“Around {src.name}” = {km:g} km buffer (set by you)"
        else:
            r = src
            text = f"{src.name}, boundary only (set by you)"
        base["region"] = {"ref": f"region:{r.id}", "resolved_from": base["region"].get("resolved_from", "")}
        assumptions.append({"field": "buffer_km", "text": text, "value": km, "base_region": src.id, "by": "you"})
    elif body.field == "max_cloud":
        base["max_cloud"] = float(body.value)
        assumptions.append({"field": "max_cloud", "text": f"Scenes with less than {float(body.value):.0f} % cloud (set by you)", "value": float(body.value), "by": "you"})
    elif body.field == "measure.threshold":
        base["measure"] = {**base.get("measure", {}), "threshold": abs(float(body.value))}
        assumptions.append({"field": "measure.threshold", "text": f"{base['measure'].get('index', 'Index')} change of {abs(float(body.value))} or more counts (set by you)", "value": abs(float(body.value)), "by": "you"})
    elif body.field == "season":
        season = str(body.value)
        reg = await db.get(Region, base["region"]["ref"].split(":", 1)[1])
        c = _shape(reg.geometry).centroid
        base["periods"] = [{"label": x["label"], "window": window(int(x["window"][:4]), season)} for x in base["periods"]]
        label = {"post_monsoon": "Post-monsoon", "summer": "Summer", "winter": "Winter", "spring": "Spring", "monsoon": "Monsoon", "autumn": "Autumn", "dry": "Dry-season"}.get(season, season)
        assumptions.append({"field": "season", "text": f"{label} windows in both years (set by you)", "value": season, "by": "you", "default": default_season(c.x, c.y)[0]})
    base["assumptions"] = assumptions
    plan = QueryPlan.model_validate(base)
    if pl.status == "draft":
        region = await _region_for(db, p.id, plan)
        spec = compile_plan(plan, await formulas_for(db, p.id, user.id, plan))
        pl.plan = {**plan.model_dump(), "assumptions": default_assumptions(plan), "estimate": estimate(spec, region.area_km2), "region_name": region.name, "title": plan.title or THEME_DEFAULTS[plan.theme]["title"]}
        pl.spec = spec.model_dump()
        out = pl
    else:
        out = await create_plan(db, p.id, user.id, plan, pl.thread_id, parent=pl)
    await db.commit()
    return await plan_view(db, out)


def preview_url(project_id: str, result_id: str) -> str:
    """Signed like tile URLs, so an <img> works with cookie sessions (web) and bearer tokens (desktop)."""
    return f"/previews/{project_id}/{result_id}.png?sig={sign(f'preview/{project_id}/{result_id}')}"


@router.get("/previews/{project_id}/{result_id}.png")
async def result_preview(project_id: str, result_id: str, sig: str, db: Db):
    """A rendered image of the Result for Paper figures and cards (after-checks map over true colour)."""
    import asyncio as _a

    from fastapi.responses import Response

    from icurus.api.routes.share import render_preview
    from icurus.core.storage import store as _store
    from icurus.core.tiles import verify

    if not verify(f"preview/{project_id}/{result_id}", sig):
        raise ApiError(403, "no_access", "This picture link is not valid.")
    r = await db.get(Result, result_id)
    if not r or r.project_id != project_id or r.status != "complete":
        raise not_found("This Result")
    p = r.project_id
    key = f"projects/{p}/results/{r.id}/preview.png"
    if not _store().exists(key):
        made = await _a.to_thread(render_preview, r, p, f"_r_{r.id}")
        if not made:
            raise not_found("A picture of this Result")
        _store().put_bytes(key, _store().get_bytes(made))
    return Response(_store().get_bytes(key), media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})
