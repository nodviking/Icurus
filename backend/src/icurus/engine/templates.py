"""From a Query Plan to a Pipeline (ICU-VIS-001 §5.2). The planner (or a person) fills the plan's
slots; this module compiles them into registry Tools only (R-2) and lists every interpretation as
an assumption (R-3)."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from icurus.engine.pipeline import REGISTRY, PipelineSpec, Step, step_title

Theme = Literal["vegetation", "water", "terrain", "urban"]
Intent = Literal["change_quantification", "current_state", "time_series", "comparison", "method_explanation"]


class PlanPeriod(BaseModel):
    label: Literal["before", "after", "single"]
    window: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}/\d{4}-\d{2}-\d{2}$")


class PlanMeasure(BaseModel):
    index: str = Field("NDVI", pattern=r"^(NDVI|EVI|NBR|NDWI|MNDWI|NDBI|VV|formula:f\w+)$")
    statistic: str = "area_of_loss"
    threshold: float = 0.15
    units: str = "km2"


class PlanRegion(BaseModel):
    ref: str  # "region:<id>"
    resolved_from: str = ""


class QueryPlan(BaseModel):
    """The planner's output: a structured object validated before any compute is spent."""

    model_config = ConfigDict(extra="forbid")
    intent: Intent = "change_quantification"
    theme: Theme = "vegetation"
    region: PlanRegion
    periods: list[PlanPeriod]
    measure: PlanMeasure = Field(default_factory=PlanMeasure)
    sources: list[str] = Field(default_factory=lambda: ["sentinel-2-l2a", "cop-dem-glo-30"])
    max_cloud: float = Field(20, ge=0, le=100)
    resolution_m: float = Field(10, ge=10, le=100)
    min_slope_deg: float | None = None
    assumptions: list[dict] = Field(default_factory=list)
    title: str | None = None


THEME_DEFAULTS = {
    "vegetation": {"index": "NDVI", "threshold": 0.15, "direction": "decrease", "label": "loss", "title": "Vegetation change"},
    "terrain": {"index": "NDVI", "threshold": 0.15, "direction": "decrease", "label": "fresh scars", "title": "Slope scars", "min_slope_deg": 15.0, "min_patch_m2": 2000.0},
    "water": {"index": "MNDWI", "threshold": 0.0, "direction": "increase", "label": "new water", "title": "Water extent change"},
    "urban": {"index": "NDBI", "threshold": 0.10, "direction": "increase", "label": "built-up growth", "title": "Built-up growth"},
}

SUPPORTED_INTENTS = {"change_quantification"}


def fmt_window(w: str) -> str:
    a, b = (date.fromisoformat(x) for x in w.split("/"))
    return f"{a.strftime('%-d %b %Y')} to {b.strftime('%-d %b %Y')}"


def compile_plan(plan: QueryPlan, formulas: dict[str, dict] | None = None) -> PipelineSpec:
    if plan.intent not in SUPPORTED_INTENTS:
        raise ValueError(f"The intent {plan.intent} is not available in this release.")
    d = THEME_DEFAULTS[plan.theme]
    periods = {p.label: p.window for p in plan.periods}
    if "before" not in periods or "after" not in periods:
        raise ValueError("A change needs a before period and an after period.")
    sar = plan.sources and plan.sources[0] == "sentinel-1-rtc"
    coll = plan.sources[0] if plan.sources and plan.sources[0] in ("sentinel-2-l2a", "landsat-c2-l2", "sentinel-1-rtc") else "sentinel-2-l2a"
    res = 30.0 if coll == "landsat-c2-l2" else plan.resolution_m
    steps: list[Step] = []

    def add(tool: str, group: int, params: dict | None = None, inputs: dict | None = None, outputs: dict | None = None):
        steps.append(Step(id=f"s{len(steps) + 1}", tool=tool, params=params or {}, inputs=inputs or {}, outputs=outputs or {}, group=group))

    add("T-05", 2, {"resolution": res}, {"region": "region"})
    for k in ("before", "after"):
        add("T-01", 1, {"collection": coll, "period": k, "window": periods[k], "max_cloud": plan.max_cloud}, {"region": "region"}, {"scenes": f"scenes_{k}"})
    for k in ("before", "after"):
        add("T-02", 1, {"period": k}, {"scenes": f"scenes_{k}", "grid": "grid"}, {"scene": f"scene_{k}"})
    for k in ("before", "after"):
        add("T-04", 2, {"period": k}, {"scene": f"scene_{k}", "grid": "grid"}, {"stack": f"raw_{k}"})
        if sar:
            add("T-07", 2, {"period": k}, {"stack": f"raw_{k}"}, {"stack": f"stack_{k}"})
        else:
            add("T-06", 2, {"period": k}, {"stack": f"raw_{k}"}, {"stack": f"stack_{k}"})
    if not sar:
        add("T-08", 3, {}, {"before": "stack_before", "after": "stack_after"})
    add("T-17", 3, {}, {"region": "region", "grid": "grid"})
    if not sar:
        add("T-18", 3, {}, {"before": "stack_before", "after": "stack_after"})

    if sar:
        # water by an automatic (Otsu) threshold on VV backscatter, bounded by sensible limits
        for k in ("before", "after"):
            add("T-13", 4, {"op": "lt", "value": "otsu", "lower": -24.0, "upper": -14.0}, {"raster": f"vv_{k}", "grid": "grid"}, {"mask": f"water_{k}", "threshold": f"t_{k}", "binary": f"index_{k}"})
        index_name = "VV"
    else:
        index_name = plan.measure.index if plan.measure.index != "VV" else d["index"]
        for k in ("before", "after"):
            if index_name.startswith("formula:"):
                f = (formulas or {}).get(index_name.split(":", 1)[1])
                if not f:
                    raise ValueError(f"The formula Tool {index_name} is not available in this Project.")
                add("T-11", 4, {"tool_id": f["id"], "tool_version": f["version"], "name": f["name"], "expression": f["expression"], "constants": f["constants"], "inputs": f["inputs"], "period": k}, {"stack": f"stack_{k}"}, {"index": f"index_{k}"})
            else:
                add("T-10", 4, {"name": index_name, "period": k}, {"stack": f"stack_{k}"}, {"index": f"index_{k}"})
        if plan.theme == "water":
            # water extent: classify each date (MNDWI above 0), then measure the change of the class
            for k in ("before", "after"):
                add("T-13", 4, {"op": "gt", "value": 0.0}, {"raster": f"index_{k}", "grid": "grid"}, {"mask": f"water_{k}", "threshold": f"t_{k}", "binary": f"class_{k}"})
    a_in, b_in = ("class_before", "class_after") if plan.theme == "water" and not sar else ("index_before", "index_after")
    add("T-12", 4, {}, {"before": a_in, "after": b_in})
    thr = 0.5 if (plan.theme == "water" or sar) else abs(plan.measure.threshold or d["threshold"])
    add(
        "T-14",
        5,
        {
            "direction": d["direction"],
            "threshold": thr,
            "measure_label": "flooded area" if sar else d["label"],
            "min_slope_deg": plan.min_slope_deg if plan.min_slope_deg is not None else d.get("min_slope_deg"),
            "min_patch_m2": d.get("min_patch_m2", 0.0),
            "optical": not sar,
            "exclude_permanent_water": plan.theme == "water",
        },
        {"before": a_in, "after": b_in, "before_stack": "stack_before", "after_stack": "stack_after", "grid": "grid", "terrain": "terrain", "region": "region"},
    )
    for n in range(23, 31):
        add(f"T-{n}", 6, {}, {"change": "change"})
    add("T-31", 6, {"title": plan.title or d["title"]}, {"change": "change", "grid": "grid", "difference": "difference"})
    if not sar:
        add("T-33", 6, {}, {"before": "stack_before", "after": "stack_after", "grid": "grid"})

    if sar:
        # insert VV extraction (T-10 has no VV index; VV is used directly after calibration)
        steps[:] = _insert_vv(steps)

    summary = summary_lines(plan, coll, index_name, thr, d, sar, (formulas or {}).get(index_name.split(":", 1)[1], {}).get("name") if index_name.startswith("formula:") else None)
    return PipelineSpec(steps=steps, given=["region"], summary=summary, checks=[f"CC-{i}" for i in range(1, 9)], outputs=["change_map", "partition", "before_after_slider" if not sar else "change_map", "terrain_3d"])


def _insert_vv(steps: list[Step]) -> list[Step]:
    out: list[Step] = []
    for s in steps:
        out.append(s)
        if s.tool == "T-07":
            k = s.params["period"]
            out.append(Step(id=f"{s.id}v", tool="T-35", params={"band": "vv"}, inputs={"stack": f"stack_{k}"}, outputs={"band": f"vv_{k}"}, group=s.group))
    return out


def summary_lines(plan: QueryPlan, coll: str, index: str, thr: float, d: dict, sar: bool, formulas_name: str | None = None) -> list[str]:
    p = {x.label: x.window for x in plan.periods}
    src = {"sentinel-2-l2a": "Sentinel-2", "landsat-c2-l2": "Landsat 8 and 9", "sentinel-1-rtc": "Sentinel-1 radar"}[coll]
    lines = [
        f"Find {src} scenes for {fmt_window(p['before'])} and {fmt_window(p['after'])}" + ("" if sar else f" under {plan.max_cloud:.0f} % cloud"),
        f"Align both on a {30 if coll == 'landsat-c2-l2' else plan.resolution_m:.0f} m grid" + (" and convert radar backscatter to decibels" if sar else ""),
    ]
    if not sar:
        lines.append("Mask cloud, cloud shadow and snow; build slope and sun angles from the elevation model")
    if sar:
        lines.append("Map open water on both dates with an automatic threshold")
        lines.append("Mark new water after the event, excluding permanent water")
    elif plan.theme == "water":
        lines.append(f"Map water on both dates with {index} above 0")
        lines.append("Mark new water, excluding permanent water")
    else:
        lines.append(f"Compute {(formulas_name or index)} and the difference")
        verb = "loss" if d["direction"] == "decrease" else "gain"
        lines.append(f"Mark {verb} {'below −' if d['direction'] == 'decrease' else 'above '}{thr}" + (f" on slopes steeper than {plan.min_slope_deg or d.get('min_slope_deg')}°" if plan.theme == "terrain" else ""))
    lines.append("Run 8 checks and grade")
    return lines


def default_assumptions(plan: QueryPlan) -> list[dict]:
    """Every interpretation made on the user's behalf, each with the field that changes it (R-3)."""
    d = THEME_DEFAULTS[plan.theme]
    # the planner's own interpretations (place, buffer, windows) are kept; standard ones are rebuilt
    # from the current values, so a changed assumption never shows its old text
    mine = {a["field"]: a for a in plan.assumptions if a.get("by") == "you"}
    out = [a for a in plan.assumptions if a.get("field") not in ("max_cloud", "measure.threshold") or a.get("by") == "you"]
    if "max_cloud" not in mine:
        out.append({"field": "max_cloud", "text": f"Scenes with less than {plan.max_cloud:.0f} % cloud", "value": plan.max_cloud})
    if plan.theme in ("vegetation", "terrain", "urban") and "measure.threshold" not in mine:
        out.append({"field": "measure.threshold", "text": f"{d['index']} change of {plan.measure.threshold or d['threshold']} or more counts as {d['label']}", "value": plan.measure.threshold or d["threshold"]})
    return out


def estimate(spec: PipelineSpec, area_km2: float) -> dict:
    secs = sum(REGISTRY[s.tool].seconds for s in spec.steps if s.tool in REGISTRY)
    units = sum(REGISTRY[s.tool].cost_units for s in spec.steps if s.tool in REGISTRY)
    scale = max(1.0, area_km2 / 100)
    return {"seconds": round(secs * min(scale, 8)), "compute_units": round(units * scale, 1)}


def plain_steps(spec: PipelineSpec) -> list[dict]:
    return [{"id": s.id, "tool": s.tool, "title": step_title(s), "group": s.group} for s in spec.steps]
