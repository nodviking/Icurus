"""The land engine as a capability family (ICU-BE-003 WP-12, p. 13 Table 4 "keep as a family",
p. 43 §13.2).

`algo.land.change_quantification` runs the existing path unchanged: the same QueryPlan the land
orchestrator builds, compile_plan, and the runner's run_job on Pipeline, Result and Job rows, so a
land question gives the same numbers, layers and tiles through either route. The data and index
steps before it in a chain (data.pc.*, algo.land.index) are deferred: they only say which
collection the engine reads. The Result maps to quantities for the findings layer, and its CC-1 to
CC-8 checks feed V-01, V-02 and V-08.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select

from icurus.core.ids import short_id
from icurus.db.models import Job, Region, Result
from icurus.db.session import maker
from icurus.engine.errors import EngineError
from icurus.engine.geo import geodesic_area_km2
from icurus.engine.templates import PlanPeriod, PlanRegion, QueryPlan
from icurus.planning.compiler import TaskSpec

COLLECTION = {"data.pc.sentinel2": "sentinel-2-l2a", "data.pc.landsat": "landsat-c2-l2", "data.pc.sentinel1_rtc": "sentinel-1-rtc"}
THEME = {"vegetation": "vegetation", "vegetation_change": "vegetation", "flood": "water", "surface_water": "water", "built_up": "urban", "urban_growth": "urban", "landslide": "terrain", "burn_scar": "vegetation"}


async def deferred(t: TaskSpec, inputs: dict[str, dict]) -> dict[str, Any]:
    """A data or index step the land engine performs itself."""
    upstream = [c for o in inputs.values() for c in o.get("collections", [])]
    own = [COLLECTION[t.capability]] if t.capability in COLLECTION else []
    return {"deferred": t.capability, "collections": own + upstream}


def periods_for(start: datetime, end: datetime, lon: float, lat: float) -> tuple[list[PlanPeriod], list[str]]:
    """Two windows to compare. Under a year: the window itself against the same window a year
    earlier. Otherwise the default season window in the first and last years."""
    from icurus.orchestrator.service import default_season, window

    last = end - timedelta(seconds=1)
    if (last - start).days < 366:
        a, b = start.date(), last.date()
        before = f"{a.replace(year=a.year - 1).isoformat()}/{b.replace(year=b.year - 1).isoformat()}"
        return [PlanPeriod(label="before", window=before), PlanPeriod(label="after", window=f"{a.isoformat()}/{b.isoformat()}")], [f"Compared with the same dates a year earlier ({before.replace('/', ' to ')})"]
    season, why = default_season(lon, lat)
    return [PlanPeriod(label="before", window=window(start.year, season)), PlanPeriod(label="after", window=window(last.year, season))], [why]


def land_runners(project_id: str, user_id: str, answer_id: str | None = None) -> dict[str, Any]:
    """Runner functions for the land family, bound to the answer's Project and user."""

    async def change(t: TaskSpec, inputs: dict[str, dict]) -> dict[str, Any]:
        from icurus.api.routes.science import create_plan
        from icurus.worker import runner

        p = t.params
        target = p.get("target") or {}
        if not target.get("geometry"):
            raise EngineError("invalid_input", "Land change needs a place with an outline.")
        start, end = (datetime.fromisoformat(x) for x in p["interval"])
        theme = THEME.get(p.get("object") or "", "vegetation")
        collections = [c for o in inputs.values() for c in o.get("collections", [])]
        sources = [collections[0] if collections else "sentinel-2-l2a", "cop-dem-glo-30"]
        geom = target["geometry"]
        lon, lat = _centre(geom)
        periods, notes = periods_for(start, end, lon, lat)
        async with maker()() as db:
            region = await db.get(Region, target["region_id"]) if target.get("region_id") else None
            if region is None:
                from shapely.geometry import shape

                region = Region(project_id=project_id, name=target.get("name", "Place"), geometry=geom, bbox=list(shape(geom).bounds), area_km2=geodesic_area_km2(geom), source="place", source_detail="from a research answer", created_by=user_id)
                db.add(region)
                await db.flush()
            plan = QueryPlan(theme=theme, region=PlanRegion(ref=f"region:{region.id}", resolved_from=target.get("name", "")), periods=periods, sources=sources)
            pl = await create_plan(db, project_id, user_id, plan, None)
            pl.status = "approved"
            lineage = short_id("r", 5)
            version = (await db.scalar(select(func.max(Result.version)).where(Result.lineage == lineage)) or 0) + 1
            # no thread_id: the research answer, not the land orchestrator, answers in the Thread
            res = Result(id=f"{lineage}.v{version}", execution_mode="real", lineage=lineage, version=version, project_id=project_id, pipeline_id=pl.id, region_id=region.id, title=pl.plan.get("title") or "Result", theme=theme, status="queued", author_id=user_id, demo=False, answer_id=answer_id)
            job = Job(project_id=project_id, result_id=res.id, title=f"{res.title}, v{version}", created_by=user_id)
            db.add_all([res, job])
            await db.commit()
            job_id, result_id = job.id, res.id
        await runner.run_job(job_id)
        async with maker()() as db:
            r = await db.get(Result, result_id)
            if r.status != "complete":
                raise EngineError((r.error or {}).get("code", "run_failed"), (r.error or {}).get("message", "The land run did not complete."))
            return result_output(r, notes)

    return {"algo.land.change_quantification": change, "algo.land.index": deferred, **{cid: deferred for cid in COLLECTION}}


def result_output(r: Result, notes: list[str] | None = None) -> dict[str, Any]:
    """A land Result as a raw output: quantities with units, the checks and the layers."""
    from icurus.algorithms import q

    v = r.values or {}
    region = v.get("region_km2")
    quantities = {
        "changed_area": q(v.get("after_checks_km2"), "km^2"),
        "changed_area_before_checks": q(v.get("before_checks_km2"), "km^2"),
        "no_valid_data": q(v.get("no_valid_data_km2"), "km^2"),
    }
    if region and v.get("no_valid_data_km2") is not None:
        quantities["valid_fraction"] = q(max(0.0, 1 - v["no_valid_data_km2"] / region), "1")
    for cid, km2 in (v.get("explained_by_check_km2") or {}).items():
        quantities[f"explained_by_{cid.lower().replace('-', '_')}"] = q(km2, "km^2")
    return {
        "kind": "scalar",
        "quantities": quantities,
        "checks": r.checks or [],
        "land_grade": r.grade,
        "result_id": r.id,
        "layers": (r.outputs or {}).get("layers", []),
        "notes": notes or [],
        "period": [p.get("window") for p in (r.evidence or {}).get("periods", [])] if isinstance((r.evidence or {}).get("periods"), list) else None,
    }


def _centre(geom: dict) -> tuple[float, float]:
    from shapely.geometry import shape

    c = shape(geom).centroid
    return c.x, c.y

