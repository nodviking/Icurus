"""One run: compile, execute, assemble the Result (values, checks, grade, Evidence card, layers)."""

from __future__ import annotations

import json
import platform
import threading
import time
from collections.abc import Callable

import numpy as np

from icurus.core.storage import store
from icurus.engine import tools as _tools  # noqa: F401 - registers the Tools
from icurus.engine.catalogue import COLLECTIONS
from icurus.engine.checks import THRESHOLDS
from icurus.engine.pipeline import PipelineSpec, RunContext, StoreCache, execute, step_title
from icurus.engine.version import ENGINE_VERSION


def run_pipeline(
    spec: PipelineSpec,
    region: dict,
    project_id: str,
    result_id: str,
    pipeline_id: str,
    emit: Callable[[dict], None],
    cancel: threading.Event,
    plan: dict | None = None,
    execution_mode: str = "real",
) -> dict:
    ctx = RunContext(
        project_id=project_id,
        result_id=result_id,
        execution_mode=execution_mode,
        workspace={"region": region},
        emit=emit,
        cancel_event=cancel,
        cache=StoreCache(store()),
    )

    t0 = time.time()
    record = execute(spec, ctx)
    outputs = ctx.workspace.get("outputs")
    final = outputs["final"]
    slider = ctx.workspace.get("slider") or {}
    checks = [c.to_dict() for c in final.checks]

    record.update({
        "seconds": round(time.time() - t0, 1),
        "host": platform.node(),
        "python": platform.python_version(),
    })

    evidence = build_evidence(
        spec, ctx, final, region, pipeline_id, record, plan
    )
    layers = outputs["layers"] + [v for v in slider.values()]

    return {
        "values": _clean(final.values),
        "checks": _clean(checks),
        "grade": final.grade,
        "reasons": final.reasons,
        "evidence": _clean(evidence),
        "outputs": {"layers": layers, "slider": slider},
        "execution": _clean(record),
    }



def _clean(v):
    """JSON-safe: numpy scalars to Python, NaN to None."""
    return json.loads(json.dumps(v, default=lambda o: o.item() if isinstance(o, np.generic) else str(o)).replace("NaN", "null"))


def build_evidence(spec: PipelineSpec, ctx: RunContext, final, region: dict, pipeline_id: str, record: dict, plan: dict | None) -> dict:
    """The six sections of the Evidence card (ICU-VIS-001 §8.12)."""
    seen = set()
    data = []
    for d in ctx.evidence.get("data", []):
        if d["id"] in seen:
            continue
        seen.add(d["id"])
        data.append(d)
    v = final.values
    licences = sorted({(d["collection_title"], d["licence"], d["attribution"]) for d in data})
    method = {
        "steps": [{"id": s.id, "tool": s.tool, "title": step_title(s), "params": s.params, "group": s.group} for s in spec.steps],
        "summary": spec.summary,
        "assumptions": (plan or {}).get("assumptions", []),
        "notes": sorted(set(ctx.evidence.get("notes", []))),
        "harmonisation": sorted({h for h in ctx.evidence.get("harmonisation", []) if h}),
        "thresholds": THRESHOLDS,
    }
    accounting = {
        "region_polygon_km2": region["area_km2"],
        "region_pixel_km2": v["region_km2"],
        "valid_km2": v["region_km2"] - v["no_valid_data_km2"],
        "no_valid_data_km2": v["no_valid_data_km2"],
        "partition": {
            "after_checks_km2": v["after_checks_km2"],
            "explained_by_check_km2": v["explained_by_check_km2"],
            "opposite_km2": v["opposite_km2"],
            "stable_km2": v["stable_km2"],
            "no_valid_data_km2": v["no_valid_data_km2"],
        },
        "pixels": v["pixels"],
        "cc8": next((c.detail for c in final.checks if c.id == "CC-8"), {}),
    }
    models = {"used": [], "deterministic": record.get("deterministic", True), "cc7": next((c.to_dict() for c in final.checks if c.id == "CC-7"), None)}
    reproduce = {
        "pipeline": pipeline_id,
        "engine": ENGINE_VERSION,
        "step_hashes": [{"id": s["id"], "hash": s["hash"]} for s in record["steps"]],
        "data_versions": [d["id"] for d in data],
        "json": spec.model_dump(),
        "python": python_script(spec, region, pipeline_id),
    }
    return {
        "data": data,
        "licences": [{"collection": c, "licence": lic, "attribution": a} for c, lic, a in licences],
        "method": method,
        "checks": [c.to_dict() for c in final.checks],
        "accounting": accounting,
        "models": models,
        "reproduce": reproduce,
        "collections": {k: {"title": c.title, "licence": c.licence} for k, c in COLLECTIONS.items()},
    }


def python_script(spec: PipelineSpec, region: dict, pipeline_id: str) -> str:
    """P4: the Pipeline exports as a Python script that re-runs it with the open engine."""
    payload = json.dumps({"pipeline": spec.model_dump(), "region": {"name": region.get("name"), "geometry": region["geometry"], "area_km2": region["area_km2"]}}, indent=1)
    return f'''"""Re-run ICURUS Pipeline {pipeline_id} with engine {ENGINE_VERSION}.

pip install "icurus[engine]=={ENGINE_VERSION}"  then  python this_file.py
The same Pipeline version, data versions and engine version give identical numbers (R-10).
"""

import json, threading
from icurus.engine.pipeline import PipelineSpec
from icurus.engine.run import run_pipeline

SPEC = json.loads(r\'\'\'{payload}\'\'\')

if __name__ == "__main__":
    out = run_pipeline(PipelineSpec.model_validate(SPEC["pipeline"]), SPEC["region"], "local", "rerun", "{pipeline_id}", print, threading.Event())
    print(json.dumps({{"values": out["values"], "grade": out["grade"]}}, indent=2))
'''
