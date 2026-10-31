"""Formula Tools (WS-10, D-5): a measurement defined without code, parsed and never executed
(R-13), shared beyond its author only after its Benchmark passes on the current engine (R-12)."""

from __future__ import annotations

import asyncio
import threading
from datetime import UTC, date, datetime, timedelta

import numpy as np
from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from icurus.api.deps import AsEditor, AsViewer, CurrentUser, Db
from icurus.core.audit import audit
from icurus.core.errors import ApiError, not_found
from icurus.core.events import broker
from icurus.core.notify import notify
from icurus.db.models import FormulaTool, Membership, Region, Role, User
from icurus.db.session import maker
from icurus.engine import tools as _tools  # noqa: F401
from icurus.engine.formula import FormulaError, evaluate, names_used, output_range, parse
from icurus.engine.pipeline import REGISTRY
from icurus.engine.version import ENGINE_VERSION

router = APIRouter(tags=["tools"])
S2 = {"B02": "blue", "B03": "green", "B04": "red", "B08": "nir", "B11": "swir1", "B12": "swir2"}


def status_of(f: FormulaTool) -> str:
    """ICU-IA-001 §10.2: Draft, Only you, Benchmark passed, Shared with Project, Benchmark out of date."""
    br = f.benchmark_result or {}
    if br.get("status") == "passed" and br.get("engine") != ENGINE_VERSION:
        return "Benchmark out of date"
    if f.scope == "project":
        return "Shared with Project"
    if br.get("status") == "passed":
        return "Benchmark passed"
    return "Only you" if f.expression else "Draft"


def tool_out(f: FormulaTool, author: User | None = None) -> dict:
    return {
        "id": f.id,
        "name": f.name,
        "description": f.description,
        "inputs": f.inputs,
        "constants": f.constants,
        "expression": f.expression,
        "output": f.output,
        "scope": f.scope,
        "in_library": f.in_library,
        "benchmarks": f.benchmarks,
        "benchmark_result": f.benchmark_result,
        "status": status_of(f),
        "author": {"id": f.author_id, "name": author.name if author else ""},
        "version": f.version,
        "updated_at": f.created_at,
        "engine": ENGINE_VERSION,
    }


@router.get("/projects/{project_id}/tools")
async def list_tools(pm: AsViewer, user: CurrentUser, db: Db):
    p, _ = pm
    rows = (await db.scalars(select(FormulaTool).where(FormulaTool.project_id == p.id, FormulaTool.deleted_at.is_(None), or_(FormulaTool.scope == "project", FormulaTool.author_id == user.id)).order_by(FormulaTool.name))).all()
    users = {u.id: u for u in (await db.scalars(select(User).where(User.id.in_({f.author_id for f in rows})))).all()} if rows else {}
    built = [{"id": t.id, "name": t.name, "group": t.group, "summary": t.summary, "version": t.version, "available": t.available, "deterministic": t.deterministic} for t in REGISTRY.values()]
    return {"formula": [tool_out(f, users.get(f.author_id)) for f in rows], "builtin": built}


class ToolIn(BaseModel):
    name: str = Field("New formula Tool", min_length=1, max_length=120)
    description: str = Field("", max_length=2000)
    inputs: list[dict] = Field(default_factory=lambda: [{"alias": "nir", "s2": "B08", "landsat": "nir08", "kind": "reflectance"}, {"alias": "red", "s2": "B04", "landsat": "red", "kind": "reflectance"}])
    constants: dict[str, float] = Field(default_factory=dict)
    expression: str = Field("", max_length=500)
    output: dict = Field(default_factory=lambda: {"type": "index", "unit": "", "range": [-1, 1]})
    benchmarks: list[dict] | None = None


async def _tool(db: Db, project_id: str, tid: str, user: User, edit: bool = False) -> FormulaTool:
    f = await db.get(FormulaTool, tid)
    if not f or f.project_id != project_id or f.deleted_at or (f.scope != "project" and f.author_id != user.id):
        raise not_found("This Tool")
    if edit and f.author_id != user.id:
        raise ApiError(403, "role", "Only the author can edit this Tool.")
    return f


def validate_tool(body: ToolIn | FormulaTool) -> dict:
    aliases = [i["alias"] for i in body.inputs]
    if len(set(aliases)) != len(aliases):
        return {"ok": False, "error": {"message": "Two inputs have the same name.", "position": None, "suggestion": None}}
    if not body.expression.strip():
        return {"ok": False, "error": {"message": "Write an expression, for example (nir - red) / (nir + red).", "position": None, "suggestion": None}}
    try:
        parse(body.expression, set(aliases) | set(body.constants))
    except FormulaError as e:
        return {"ok": False, "error": e.to_dict()}
    used = sorted(names_used(body.expression))
    rng = output_range(body.expression, body.constants, [a for a in aliases if a in used])
    return {"ok": True, "uses": used, "range": rng}


@router.post("/projects/{project_id}/tools", status_code=201)
async def create_tool(body: ToolIn, pm: AsEditor, user: CurrentUser, db: Db):
    p, _ = pm
    f = FormulaTool(project_id=p.id, author_id=user.id, name=body.name, description=body.description, inputs=body.inputs, constants=body.constants, expression=body.expression, output=body.output, benchmarks=body.benchmarks or [])
    db.add(f)
    audit(db, "tool.created", actor=user.id, project=p.id, target=f.id)
    await db.commit()
    return tool_out(f, user)


@router.get("/projects/{project_id}/tools/{tid}")
async def get_tool(tid: str, pm: AsViewer, user: CurrentUser, db: Db):
    f = await _tool(db, pm[0].id, tid, user)
    return {**tool_out(f, await db.get(User, f.author_id)), "validation": validate_tool(f)}


@router.put("/projects/{project_id}/tools/{tid}")
async def save_tool(tid: str, body: ToolIn, pm: AsEditor, user: CurrentUser, db: Db):
    """A definition change makes earlier Benchmark results stale (R-12)."""
    p, _ = pm
    f = await _tool(db, p.id, tid, user, edit=True)
    changed = (f.expression, f.constants, f.inputs) != (body.expression, body.constants, body.inputs)
    f.name, f.description, f.inputs, f.constants, f.expression, f.output = body.name, body.description, body.inputs, body.constants, body.expression, body.output
    if body.benchmarks is not None:
        f.benchmarks = body.benchmarks
    if changed:
        f.version += 1
        f.benchmark_result = {**(f.benchmark_result or {}), "status": "stale"} if f.benchmark_result else {}
        if f.scope == "project":
            f.scope = "private"  # back to private until its Benchmark passes again
    await db.commit()
    return {**tool_out(f, user), "validation": validate_tool(f)}


@router.post("/projects/{project_id}/tools/validate")
async def validate_expression(body: ToolIn, pm: AsViewer):
    return validate_tool(body)


# ---------- preview and Benchmarks ----------


def _region_values(f_inputs: list[dict], expression: str, constants: dict, geom: dict, day: str) -> dict:
    """Evaluate the expression on the clearest Sentinel-2 scene near `day` over a Region. The
    statistic is the Region mean of valid pixels (cloud, shadow and snow masked)."""
    from icurus.engine import catalogue as cat
    from icurus.engine.geo import Grid, bbox
    from icurus.engine.tools.builtin import _harmonise, _read

    g = Grid.for_region(geom, 20)
    d = date.fromisoformat(day)
    window = f"{(d - timedelta(days=7)).isoformat()}/{(d + timedelta(days=7)).isoformat()}"
    items = cat.search("sentinel-2-l2a", bbox(geom), window, 60)
    if not items:
        raise ApiError(422, "no_scene", f"No Sentinel-2 scene within a week of {day} over this Region.")
    mask = g.region_mask(geom)
    best, its, _ = cat.best_day(items, g, mask, window, "SCL")
    coll = cat.COLLECTIONS["sentinel-2-l2a"]
    st, _ = _harmonise(_read(coll, {"date": best, "items": its, "collection": coll.id}, g))
    valid = mask & cat.valid_scl(st["bands"]["scl"])
    bands = {i["alias"]: st["bands"][S2.get(i.get("s2", ""), i["alias"])] for i in f_inputs}
    v = evaluate(expression, bands, constants)
    vals = v[valid & np.isfinite(v)]
    return {"scene_date": best, "values": vals, "array": np.where(valid, v, np.nan), "grid": g, "bands": st["bands"], "valid": valid}


class PreviewIn(BaseModel):
    region_id: str
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


@router.post("/projects/{project_id}/tools/{tid}/preview")
async def preview(tid: str, body: PreviewIn, pm: AsViewer, user: CurrentUser, db: Db):
    """WS-10.b: preview only. Not a Result, not graded, not shareable."""
    p, _ = pm
    f = await _tool(db, p.id, tid, user)
    r = await db.get(Region, body.region_id)
    if not r or r.project_id != p.id:
        raise not_found("This Region")
    if r.area_km2 > 500:
        raise ApiError(422, "region_too_large", "Previews run on Regions up to 500 km².")
    out = await asyncio.to_thread(_region_values, f.inputs, f.expression, f.constants, r.geometry, body.date)
    vals = out["values"]
    lo, hi = (f.output or {}).get("range", [None, None])
    flagged = int(((vals < lo) | (vals > hi)).sum()) if lo is not None and hi is not None and vals.size else 0
    return {"scene_date": out["scene_date"], "mean": float(vals.mean()) if vals.size else None, "p10": float(np.percentile(vals, 10)) if vals.size else None, "p90": float(np.percentile(vals, 90)) if vals.size else None, "valid_pixels": int(vals.size), "out_of_range": flagged, "note": "Preview only. Not a Result, not graded, not shareable."}


_running: dict[str, threading.Event] = {}


@router.post("/projects/{project_id}/tools/{tid}/benchmark", status_code=202)
async def run_benchmark(tid: str, pm: AsEditor, user: CurrentUser, db: Db):
    """Runs every case through the engine on its reference data; results carry the engine version
    and time (R-12)."""
    p, _ = pm
    f = await _tool(db, p.id, tid, user, edit=True)
    if not f.benchmarks:
        raise ApiError(422, "no_cases", "Add at least one Benchmark case first.")
    for c in f.benchmarks:
        if c.get("expected") is None or not c.get("tolerance") or not c.get("source"):
            raise ApiError(422, "case_incomplete", "Each case needs an expected value, a tolerance and the source of the expected value.")
    f.benchmark_result = {"status": "running", "engine": ENGINE_VERSION, "cases": [{"status": "queued"} for _ in f.benchmarks], "started": datetime.now(UTC).isoformat()}
    await db.commit()
    asyncio.create_task(_bench(p.id, f.id, user.id))
    return {"status": "running"}


async def _bench(project_id: str, tid: str, user_id: str) -> None:
    from icurus.engine.tools.builtin import compute_index

    async with maker()() as db:
        f = await db.get(FormulaTool, tid)
        cases = list(f.benchmarks)
        results = []
        for i, c in enumerate(cases):
            res = {"status": "running"}
            f.benchmark_result = {**f.benchmark_result, "cases": results + [res] + [{"status": "queued"}] * (len(cases) - i - 1)}
            await db.commit()
            broker.publish(project_id, {"type": "tool_changed", "tool": tid})
            try:
                r = await db.get(Region, c["region_id"])
                out = await asyncio.to_thread(_region_values, f.inputs, f.expression, f.constants, r.geometry, c["date"])
                vals = out["values"]
                kind = c.get("type", "scalar")
                if kind == "scalar":
                    got = float(vals.mean())
                elif kind == "statistic":
                    got = float(np.percentile(vals, float(c.get("percentile", 50))))
                elif kind == "builtin":
                    ref = compute_index(c.get("builtin", "NDVI"), out["bands"])
                    a, b = out["array"], np.where(out["valid"], ref, np.nan)
                    m = np.isfinite(a) & np.isfinite(b)
                    got = float(np.abs(a[m] - b[m]).max()) if m.any() else float("nan")
                    c = {**c, "expected": 0.0}
                else:
                    raise ApiError(422, "unsupported", "Reference-raster Benchmarks need an uploaded reference Dataset (coming with Dataset Pipelines).")
                tol = float(c["tolerance"])
                exp = float(c["expected"])
                gap = abs(got - exp) if kind != "builtin" else got
                passed = gap <= (tol if c.get("tolerance_kind", "absolute") == "absolute" else abs(exp) * tol)
                res = {"status": "passed" if passed else "failed", "got": got, "expected": exp, "gap": gap, "scene_date": out["scene_date"], "valid_pixels": int(vals.size)}
            except ApiError as e:
                res = {"status": "error", "message": e.message}
            except Exception as e:  # noqa: BLE001
                res = {"status": "error", "message": str(e)[:200]}
            results.append(res)
        ok = all(r["status"] == "passed" for r in results)
        f.benchmark_result = {"status": "passed" if ok else "failed", "engine": ENGINE_VERSION, "ran_at": datetime.now(UTC).isoformat(), "cases": results, "tool_version": f.version}
        await notify(db, user_id, "benchmark_finished", f"Benchmark of {f.name} {'passed' if ok else 'failed'}", f"/projects/{project_id}/tools/{tid}#benchmarks", project_id)
        await db.commit()
    broker.publish(project_id, {"type": "tool_changed", "tool": tid})


class ShareIn(BaseModel):
    library: bool = False


@router.post("/projects/{project_id}/tools/{tid}/share")
async def share_tool(tid: str, body: ShareIn, pm: AsEditor, user: CurrentUser, db: Db):
    """WS-10.g: only after a passed Benchmark on the current engine (R-12)."""
    p, _ = pm
    f = await _tool(db, p.id, tid, user, edit=True)
    br = f.benchmark_result or {}
    if br.get("status") != "passed" or br.get("engine") != ENGINE_VERSION or br.get("tool_version") != f.version:
        raise ApiError(409, "benchmark_required", f"Run and pass a Benchmark on engine {ENGINE_VERSION} first.")
    f.scope = "project"
    f.in_library = f.in_library or body.library
    audit(db, "tool.shared", actor=user.id, project=p.id, target=f.id)
    await db.commit()
    return tool_out(f, user)


@router.post("/projects/{project_id}/tools/{tid}/library")
async def to_library(tid: str, pm: AsEditor, user: CurrentUser, db: Db):
    f = await _tool(db, pm[0].id, tid, user, edit=True)
    if (f.benchmark_result or {}).get("status") != "passed":
        raise ApiError(409, "benchmark_required", "Only a benchmarked Tool can go into your library.")
    f.in_library = True
    await db.commit()
    return tool_out(f, user)


@router.delete("/projects/{project_id}/tools/{tid}", status_code=204)
async def delete_tool(tid: str, pm: AsEditor, user: CurrentUser, db: Db):
    f = await _tool(db, pm[0].id, tid, user, edit=True)
    f.deleted_at = datetime.now(UTC)
    await db.commit()


@router.get("/me/tools")
async def my_library(user: CurrentUser, db: Db):
    rows = (await db.scalars(select(FormulaTool).where(FormulaTool.author_id == user.id, FormulaTool.in_library.is_(True), FormulaTool.deleted_at.is_(None), FormulaTool.installed_from.is_(None)))).all()
    return [{"id": f.id, "name": f.name, "description": f.description, "project_id": f.project_id, "benchmark": {"status": "passed" if status_of(f) != "Benchmark out of date" and (f.benchmark_result or {}).get("status") == "passed" else "out_of_date", "engine": (f.benchmark_result or {}).get("engine"), "ran_at": (f.benchmark_result or {}).get("ran_at")}} for f in rows]


@router.post("/projects/{project_id}/tools/{tid}/install", status_code=201)
async def install(project_id: str, tid: str, user: CurrentUser, db: Db):
    """AC-03.d: add a library Tool to a Project where you are an Editor, in Project scope."""
    m = await db.scalar(select(Membership).where(Membership.project_id == project_id, Membership.user_id == user.id))
    if not m or m.role == Role.viewer:
        raise ApiError(403, "role", "You need to be an Editor of that Project.")
    src = await db.get(FormulaTool, tid)
    if not src or src.author_id != user.id or not src.in_library:
        raise not_found("This Tool")
    if (src.benchmark_result or {}).get("engine") != ENGINE_VERSION:
        raise ApiError(409, "benchmark_required", "Re-run its Benchmark on the current engine first.")
    f = FormulaTool(project_id=project_id, author_id=user.id, name=src.name, description=src.description, inputs=src.inputs, constants=src.constants, expression=src.expression, output=src.output, scope="project", benchmarks=src.benchmarks, benchmark_result=src.benchmark_result, version=src.version, installed_from=src.id)
    db.add(f)
    await db.commit()
    return tool_out(f, user)
