"""The built-in Tool registry of the first release (ICU-VIS-001 §9.2), T-01 to T-34.

Workspace conventions: `region` is {id, name, geometry, area_km2}; a *stack* is
{"bands": {standard name: array}, "meta": {...}}; rasters are float32 arrays on the run's grid.
"""

from __future__ import annotations

import warnings
from datetime import date
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field
from scipy import ndimage

from icurus.core.storage import store
from icurus.engine import catalogue as cat
from icurus.engine import outputs as out
from icurus.engine.analysis import SCL_INVALID, ChangeSpec, ChangeState, DateInputs
from icurus.engine.checks import slope_aspect
from icurus.engine.errors import EngineError
from icurus.engine.geo import Grid, bbox
from icurus.engine.pipeline import RunContext, ToolSpec, declare, tool
from icurus.engine.trust import CHECK_NAMES


class P(BaseModel):
    model_config = ConfigDict(extra="forbid")


Period = Literal["before", "after", "single"]
WINDOW = r"^\d{4}-\d{2}-\d{2}/\d{4}-\d{2}-\d{2}$"
OPTICAL = ["sentinel-2-l2a", "landsat-c2-l2"]


def _year(meta: dict) -> str:
    return (meta.get("date") or "")[:4]


# ---------- Find ----------


class FindParams(P):
    collection: Literal["sentinel-2-l2a", "landsat-c2-l2", "sentinel-1-rtc"] = "sentinel-2-l2a"
    period: Period = "before"
    window: str = Field(pattern=WINDOW, description="ISO date range, start/end")
    max_cloud: float = Field(20, ge=0, le=100, description="Scene cloud cover limit, per cent")


@tool(ToolSpec("T-01", "Find scenes", "Find", "Search a STAC collection by Region, window and cloud limit", "Find {period} scenes in {window} with less than {max_cloud:.0f} % cloud", FindParams, {"region": "region"}, {"scenes": "scene_list"}, seconds=4, cost_units=0.05))
def find_scenes(ctx: RunContext, p: FindParams, region):
    items = cat.search(p.collection, bbox(region["geometry"]), p.window, p.max_cloud if p.collection in OPTICAL else None)
    if not items:
        raise EngineError(
            "no_scene",
            f"No {cat.COLLECTIONS[p.collection].title} scene under {p.max_cloud:.0f} % cloud in {p.window.replace('/', ' to ')}.",
            recovery="Widen the window, raise the cloud limit, or use radar (Sentinel-1).",
        )
    return {"scenes": {"collection": p.collection, "window": p.window, "period": p.period, "items": items}}


class BestParams(P):
    period: Period = "before"


@tool(ToolSpec("T-02", "Best scene", "Find", "Pick the best scene per window by valid coverage of the Region", "Pick the clearest {period} date over the Region", BestParams, {"scenes": "scene_list", "grid": "grid"}, {"scene": "scene"}, seconds=8, cost_units=0.2))
def best_scene(ctx: RunContext, p: BestParams, scenes, grid):
    coll = cat.COLLECTIONS[scenes["collection"]]
    g = Grid.from_dict(grid["grid"])
    scl = coll.bands.get("scl") if coll.id == "sentinel-2-l2a" else None
    day, items, info = cat.best_day(scenes["items"], g, grid["mask"], scenes["window"], scl)
    best = max((c["valid_share"] or 0) for c in info["candidates"])
    usable = [c for c in info["candidates"] if (c["valid_share"] or 0) >= 0.3]
    if scl and best < MIN_SINGLE and len(usable) > 1:
        # ICU-VIS-001 §7.3: a median composite of valid observations when no single scene is clear enough
        days = cat.group_by_day(scenes["items"])
        chosen = sorted(c["date"] for c in usable)
        note = f"No single {p.period} date covered more than {round(best * 100)} % of the Region with valid data, so a median composite of {len(chosen)} dates was used ({', '.join(chosen)})."
        return {"scene": {"collection": coll.id, "date": chosen[len(chosen) // 2], "composite": [{"date": d, "items": days[d]} for d in chosen], "items": [i for d in chosen for i in days[d]], "period": p.period, "choice": info}, "_evidence": {"notes": [note]}}
    return {"scene": {"collection": coll.id, "date": day, "items": items, "period": p.period, "choice": info}}


MIN_SINGLE = 0.8


class CompositeParams(P):
    period: Period = "before"
    max_dates: int = Field(6, ge=2, le=20)


@tool(ToolSpec("T-03", "Composite", "Find", "Median composite of valid observations in a window", "Make a median composite of up to {max_dates} {period} dates", CompositeParams, {"scenes": "scene_list", "grid": "grid"}, {"stack": "stack"}, seconds=40, cost_units=1.5))
def composite(ctx: RunContext, p: CompositeParams, scenes, grid):
    coll = cat.COLLECTIONS[scenes["collection"]]
    g = Grid.from_dict(grid["grid"])
    days = cat.group_by_day(scenes["items"])
    chosen = sorted(days, key=lambda d: np.mean([i["properties"].get("eo:cloud_cover", 0) or 0 for i in days[d]]))[: p.max_dates]
    stacks = []
    for d in chosen:
        ctx.check_cancelled()
        st = _read(coll, {"date": d, "items": days[d], "collection": coll.id}, g)
        st = _harmonise(st)[0]
        scl = st["bands"].get("scl")
        bad = np.isin(scl, SCL_INVALID) if scl is not None else np.zeros((g.height, g.width), bool)
        stacks.append({k: np.where(bad, np.nan, v) for k, v in st["bands"].items() if k != "scl"})
    bands = {k: np.nanmedian(np.stack([s[k] for s in stacks]), axis=0).astype("float32") for k in stacks[0]}
    bands["scl"] = np.where(np.isfinite(bands["red"]), 4, 0).astype("float32")
    meta = {"date": chosen[len(chosen) // 2], "dates": sorted(chosen), "platform": coll.title, "collection": coll.id, "composite": True}
    return {"stack": {"bands": bands, "meta": meta}, "_evidence": {"data": [_data_entry(coll, i) for d in chosen for i in days[d]]}}


# ---------- Prepare ----------


class GridParams(P):
    resolution: float = Field(10, ge=10, le=100, description="Pixel size, metres")


@tool(ToolSpec("T-05", "Align grid", "Prepare", "Reproject and resample all inputs onto one grid", "Align everything on a {resolution:.0f} m grid", GridParams, {"region": "region"}, {"grid": "grid"}, seconds=1))
def align_grid(ctx: RunContext, p: GridParams, region):
    g = Grid.for_region(region["geometry"], p.resolution)
    if g.width * g.height > 60_000_000:
        raise EngineError("region_too_large", "This Region is too large to analyse at this resolution.", recovery="Draw a smaller Region, or split it into tiles.")
    return {"grid": {"grid": g.to_dict(), "mask": g.region_mask(region["geometry"]), "pixel_km2": g.pixel_area_km2().astype("float64")}}


def _read(coll: cat.Collection, scene: dict, g: Grid) -> dict:
    names = [k for k in coll.bands if k != "qa"] + (["qa"] if "qa" in coll.bands else [])
    assets = [coll.bands[n] for n in names]
    resampling = {coll.bands[n]: ("nearest" if n in ("scl", "qa") else "bilinear") for n in names}
    arrays = cat.load(scene["items"], g, assets, resampling=resampling)
    bands = {n: arrays[coll.bands[n]].astype("float32") for n in names}
    s0 = cat.item_summary(scene["items"][0])
    meta = {**s0, "date": scene["date"], "collection": coll.id, "items": [i["id"] for i in scene["items"]], "platform": s0["platform"]}
    return {"bands": bands, "meta": meta}


def _composite(coll: cat.Collection, scene: dict, g: Grid, ctx: RunContext) -> dict:
    """Median of the valid observations of several dates, each harmonised first (baselines differ)."""
    parts = []
    metas = []
    for day in scene["composite"]:
        ctx.check_cancelled()
        st, _ = _harmonise(_read(coll, {"date": day["date"], "items": day["items"], "collection": coll.id}, g))
        scl = st["bands"].get("scl")
        bad = ~cat.valid_scl(scl) if scl is not None else np.zeros((g.height, g.width), bool)
        parts.append({k: np.where(bad, np.nan, v) for k, v in st["bands"].items() if k != "scl"})
        metas.append(st["meta"])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # all-NaN pixels stay NaN (no valid data)
        bands = {k: np.nanmedian(np.stack([x[k] for x in parts]), axis=0).astype("float32") for k in parts[0]}
    # the composite's classification: valid where any date was valid, so masks and checks agree
    bands["scl"] = np.where(np.isfinite(bands["red"]), 4, 0).astype("float32")
    mid = metas[len(metas) // 2]
    zen = [m["sun_zenith"] for m in metas if m.get("sun_zenith") is not None]
    azi = [m["sun_azimuth"] for m in metas if m.get("sun_azimuth") is not None]
    meta = {**mid, "date": scene["date"], "dates": [d["date"] for d in scene["composite"]], "composite": True, "harmonised": True, "sun_zenith": float(np.median(zen)) if zen else None, "sun_azimuth": float(np.median(azi)) if azi else None, "harmonised_by": next((m.get("harmonised_by") for m in metas if m.get("harmonised_by")), None)}
    return {"bands": bands, "meta": meta}


def _data_entry(coll: cat.Collection, item: dict) -> dict:
    s = cat.item_summary(item)
    return {**s, "collection_title": coll.title, "licence": coll.licence, "attribution": coll.attribution.replace("[year]", s["date"][:4]), "level": s.get("level")}


class ReadParams(P):
    period: Period = "before"


@tool(ToolSpec("T-04", "Read window", "Prepare", "Read the Region window of the selected assets as COG", "Read the {period} scene over the Region", ReadParams, {"scene": "scene", "grid": "grid"}, {"stack": "stack"}, seconds=25, cost_units=0.5))
def read_window(ctx: RunContext, p: ReadParams, scene, grid):
    coll = cat.COLLECTIONS[scene["collection"]]
    g = Grid.from_dict(grid["grid"])
    if scene.get("composite"):
        st = _composite(coll, scene, g, ctx)
    else:
        st = _read(coll, scene, g)
    if coll.id == "sentinel-2-l2a":
        ctx.evidence["notes"].append("Bands at 20 m (B11, B12) were resampled to the 10 m grid with bilinear interpolation; the classification layer with nearest neighbour.")
    return {"stack": st, "_evidence": {"data": [_data_entry(coll, i) for i in scene["items"]]}}


def _harmonise(stack: dict) -> tuple[dict, str | None]:
    if stack["meta"].get("harmonised"):
        return stack, stack["meta"].get("harmonised_by")
    b = dict(stack["bands"])
    meta = dict(stack["meta"])
    rule = None
    refl = [k for k in ("blue", "green", "red", "nir", "swir1", "swir2") if k in b]
    if meta.get("collection") == "sentinel-2-l2a":
        baseline = float(meta.get("baseline") or 0)
        offset = 1000.0 if baseline >= 4.0 else 0.0
        for k in refl:
            v = b[k]
            b[k] = np.where(v == 0, np.nan, (v - offset) / 10000.0).astype("float32")
        if offset:
            rule = "Sentinel-2 processing baseline 04.00 offset of 1000 removed"
    elif meta.get("collection") == "landsat-c2-l2":
        for k in refl:
            v = b[k]
            b[k] = np.where(v == 0, np.nan, v * 0.0000275 - 0.2).astype("float32")
        rule = "Landsat Collection 2 scale 0.0000275 and offset −0.2 applied"
        qa = b.pop("qa").astype("uint16")
        # QA_PIXEL bits to the Sentinel-2 SCL classes, so masks and checks treat both alike
        scl = np.full(qa.shape, 4, "float32")
        scl[(qa & (1 << 5)) > 0] = 11
        scl[(qa & (1 << 4)) > 0] = 3
        scl[(qa & (1 << 2)) > 0] = 10
        scl[(qa & (1 << 3)) > 0] = 9
        scl[(qa & 1) > 0] = 0
        b["scl"] = scl
    meta["harmonised_by"] = rule
    meta["harmonised"] = True
    return {"bands": b, "meta": meta}, rule


class HarmParams(P):
    period: Period = "before"


@tool(ToolSpec("T-06", "Harmonise", "Prepare", "Apply known scale, offset and baseline corrections", "Apply known calibration corrections to the {period} scene", HarmParams, {"stack": "stack"}, {"stack": "stack"}, seconds=1))
def harmonise(ctx: RunContext, p: HarmParams, stack):
    st, rule = _harmonise(stack)
    ev = {"harmonisation": [rule]} if rule else {}
    return {"stack": st, "_evidence": ev}


class SarParams(P):
    period: Period = "before"
    window_px: int = Field(5, ge=3, le=9)


def lee_filter(img: np.ndarray, size: int) -> np.ndarray:
    m = ndimage.uniform_filter(np.nan_to_num(img), size)
    m2 = ndimage.uniform_filter(np.nan_to_num(img) ** 2, size)
    var = np.maximum(m2 - m * m, 0)
    overall = np.nanvar(img)
    w = var / (var + overall + 1e-12)
    return m + w * (np.nan_to_num(img) - m)


@tool(ToolSpec("T-07", "SAR calibrate", "Prepare", "Calibrate Sentinel-1 backscatter to dB and filter speckle", "Convert {period} radar backscatter to decibels and filter speckle ({window_px}×{window_px} Lee)", SarParams, {"stack": "stack"}, {"stack": "stack"}, seconds=3))
def sar_calibrate(ctx: RunContext, p: SarParams, stack):
    b = {}
    for k, v in stack["bands"].items():
        lin = np.where(v > 0, v, np.nan)
        f = lee_filter(lin, p.window_px)
        b[k] = np.where(np.isfinite(lin), 10 * np.log10(np.maximum(f, 1e-6)), np.nan).astype("float32")
    return {"stack": {"bands": b, "meta": {**stack["meta"], "calibration": "gamma0 RTC, dB"}}}


class MaskParams(P):
    classes: list[int] = Field(default_factory=lambda: list(SCL_INVALID))
    dilation_px: int = Field(3, ge=0, le=10)


@tool(ToolSpec("T-08", "Mask", "Prepare", "Apply class or quality masks (SCL, QA) with dilation", "Mask clouds, shadows and snow (classes {classes})", MaskParams, {"before": "stack", "after": "stack"}, {"masks": "masks"}, seconds=1))
def mask(ctx: RunContext, p: MaskParams, before, after):
    res = {}
    for k, st in (("before", before), ("after", after)):
        scl = st["bands"].get("scl")
        m = np.isin(scl, p.classes) if scl is not None else np.zeros_like(next(iter(st["bands"].values())), bool)
        if p.dilation_px:
            cloud = np.isin(scl, [3, 8, 9, 10]) if scl is not None else m
            m |= ndimage.binary_dilation(cloud, iterations=p.dilation_px)
        res[k] = m
    return {"masks": {**res, "classes": p.classes, "dilation_px": p.dilation_px}}


@tool(ToolSpec("T-09", "Clip to Region", "Prepare", "Apply the Region mask with the centre-point rule", "Clip to the Region (pixels count by their centre point)", P, {"grid": "grid"}, {"grid": "grid"}, seconds=0.1))
def clip(ctx: RunContext, p: P, grid):
    return {"grid": grid}


# ---------- Measure ----------

INDICES = {
    "NDVI": ("nir", "red"),
    "NBR": ("nir", "swir2"),
    "NDWI": ("green", "nir"),
    "MNDWI": ("green", "swir1"),
    "NDBI": ("swir1", "nir"),
    "NDSI": ("green", "swir1"),
}


def compute_index(name: str, b: dict[str, np.ndarray]) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        if name == "EVI":
            r = 2.5 * (b["nir"] - b["red"]) / (b["nir"] + 6 * b["red"] - 7.5 * b["blue"] + 1)
        elif name in INDICES:
            x, y = INDICES[name]
            r = (b[x] - b[y]) / (b[x] + b[y])
        else:
            raise EngineError("plan_invalid", f"Unknown index {name}.")
    return np.where(np.isfinite(r), r, np.nan).astype("float32")


class IndexParams(P):
    name: Literal["NDVI", "EVI", "NBR", "NDWI", "MNDWI", "NDBI", "NDSI"] = "NDVI"
    period: Period = "before"


@tool(ToolSpec("T-10", "Index", "Measure", "Compute a named spectral index", "Compute {name} for the {period} scene", IndexParams, {"stack": "stack"}, {"index": "raster"}, seconds=1))
def index(ctx: RunContext, p: IndexParams, stack):
    return {"index": compute_index(p.name, stack["bands"])}


@tool(ToolSpec("T-12", "Difference", "Measure", "Subtract two rasters (after minus before)", "Subtract before from after", P, {"before": "raster", "after": "raster"}, {"difference": "raster"}, seconds=0.5))
def difference(ctx: RunContext, p: P, before, after):
    return {"difference": (after - before).astype("float32")}


def otsu(values: np.ndarray, bins: int = 256) -> float:
    v = values[np.isfinite(values)]
    if v.size == 0:
        return float("nan")
    hist, edges = np.histogram(v, bins)
    centres = (edges[:-1] + edges[1:]) / 2
    w0 = np.cumsum(hist)
    w1 = w0[-1] - w0
    m0 = np.cumsum(hist * centres) / np.maximum(w0, 1)
    m1 = (np.sum(hist * centres) - np.cumsum(hist * centres)) / np.maximum(w1, 1)
    between = w0 * w1 * (m0 - m1) ** 2
    return float(centres[int(np.argmax(between))])


class ThresholdParams(P):
    op: Literal["lt", "gt"] = "lt"
    value: float | Literal["otsu"] = -0.15
    lower: float | None = None
    upper: float | None = None


@tool(ToolSpec("T-13", "Threshold", "Measure", "Classify by threshold or automatic (Otsu) threshold", "Mark pixels {op} {value}", ThresholdParams, {"raster": "raster", "grid": "grid"}, {"mask": "mask", "threshold": "number", "binary": "raster"}, seconds=0.5))
def threshold(ctx: RunContext, p: ThresholdParams, raster, grid):
    t = otsu(np.where(grid["mask"], raster, np.nan)) if p.value == "otsu" else float(p.value)
    if p.value == "otsu":
        if p.lower is not None:
            t = max(t, p.lower)
        if p.upper is not None:
            t = min(t, p.upper)
    with np.errstate(invalid="ignore"):
        m = (raster < t) if p.op == "lt" else (raster > t)
    binary = np.where(np.isfinite(raster), m.astype("float32"), np.nan).astype("float32")
    return {"mask": m & grid["mask"], "threshold": t, "binary": binary}


class PatchParams(P):
    min_area_m2: float = Field(2000, ge=0)


@tool(ToolSpec("T-16", "Patch filter", "Measure", "Remove connected patches below a minimum area", "Ignore patches smaller than {min_area_m2:.0f} m²", PatchParams, {"mask": "mask", "grid": "grid"}, {"mask": "mask"}, seconds=1))
def patch_filter(ctx: RunContext, p: PatchParams, mask, grid):
    res = grid["grid"]["resolution"]
    min_px = max(1, round(p.min_area_m2 / (res * res)))
    lab, n = ndimage.label(mask)
    if n == 0:
        return {"mask": mask}
    sizes = np.bincount(lab.ravel())
    keep = sizes >= min_px
    keep[0] = False
    return {"mask": keep[lab]}


# ---------- Terrain ----------


@tool(ToolSpec("T-17", "Terrain", "Terrain", "Slope, aspect and surface normals from DEM", "Build slope and aspect from the Copernicus 30 m elevation model", P, {"region": "region", "grid": "grid"}, {"terrain": "terrain"}, seconds=8, cost_units=0.2))
def terrain(ctx: RunContext, p: P, region, grid):
    coll = cat.COLLECTIONS["cop-dem-glo-30"]
    g = Grid.from_dict(grid["grid"])
    try:
        items = cat.search(coll.id, bbox(region["geometry"]), "2021-01-01/2025-01-01")
        if not items:
            raise EngineError("dem_unavailable", "No elevation tiles cover this Region.")
        dem = cat.load(items, g, [coll.bands["elevation"]], resampling="bilinear")[coll.bands["elevation"]].astype("float32")
        dem = np.where(dem < -1000, np.nan, dem)
    except EngineError as e:
        if e.code == "provider_busy":
            raise
        return {"terrain": {"dem": None, "error": e.message}}
    except Exception as e:  # noqa: BLE001 - CC-2 reports "could not run" with the reason (R-5)
        return {"terrain": {"dem": None, "error": str(e)}}
    slope, _aspect = slope_aspect(np.nan_to_num(dem, nan=float(np.nanmean(dem))), g.resolution)
    ev = {"data": [{**_data_entry(coll, items[0]), "date": "2021", "datetime": None, "role": "elevation"}]}
    return {"terrain": {"dem": dem, "slope_deg": np.degrees(slope).astype("float32"), "error": None}, "_evidence": ev}


@tool(ToolSpec("T-18", "Sun geometry", "Terrain", "Sun zenith and azimuth per scene from metadata", "Read the sun's position at each acquisition", P, {"before": "stack", "after": "stack"}, {"sun": "sun"}, seconds=0.1))
def sun_geometry(ctx: RunContext, p: P, before, after):
    s = {k: {"zenith": st["meta"].get("sun_zenith"), "azimuth": st["meta"].get("sun_azimuth"), "date": st["meta"]["date"]} for k, st in (("before", before), ("after", after))}
    return {"sun": s}


declare(ToolSpec("T-19", "Illumination", "Terrain", "cos i and its change between dates", "Compute solar incidence on slopes for both dates", P, {}, {}, version="1.0.0"))
declare(ToolSpec("T-20", "Cast shadow", "Terrain", "Line-of-sight terrain shadow per date", "Trace terrain shadows towards the sun", P, {}, {}, version="1.0.0"))
# T-19 and T-20 run inside CC-2 (T-24), which needs both together; they are listed so plans can name them.
declare(ToolSpec("T-21", "Segment (model)", "Model", "Specialist-model segmentation on a GPU worker", "Segment with a specialist model", P, available=False, unavailable_reason="Runs as model.prithvi.flood_segmentation and model.prithvi.burn_scar_segmentation on the Terra worker (ICU-BE-003 WP-13). Use the built-in index method here.", deterministic=False))


# ---------- Change analysis and checks ----------


class ChangeParams(P):
    direction: Literal["decrease", "increase"] = "decrease"
    threshold: float = Field(0.15, gt=0, le=2)
    measure_label: str = "loss"
    min_slope_deg: float | None = Field(None, ge=0, le=60)
    min_patch_m2: float = Field(0, ge=0)
    optical: bool = True
    exclude_permanent_water: bool = False


@tool(
    ToolSpec(
        "T-14",
        "Zonal statistics",
        "Measure",
        "Area, mean, percentiles per Region or class; here the partition of the change",
        "Measure the change: {measure_label} beyond {threshold}",
        ChangeParams,
        {"before": "raster", "after": "raster", "before_stack": "stack", "after_stack": "stack", "grid": "grid", "terrain": "terrain", "region": "region"},
        {"change": "change_state"},
        seconds=3,
    )
)
def zonal_change(ctx: RunContext, p: ChangeParams, before, after, before_stack, after_stack, grid, terrain, region):
    g = Grid.from_dict(grid["grid"])

    def di(idx, st):
        b, m = st["bands"], st["meta"]
        return DateInputs(index=idx, when=date.fromisoformat(m["date"]), scl=b.get("scl"), green=b.get("green"), swir1=b.get("swir1"), sun_zenith=m.get("sun_zenith"), sun_azimuth=m.get("sun_azimuth"), meta=m)

    exclude = None
    ev: dict = {}
    if p.exclude_permanent_water:
        jrc = cat.COLLECTIONS["jrc-gsw"]
        items = cat.search(jrc.id, bbox(region["geometry"]), "1984-01-01/2025-01-01")
        if items:
            occ = cat.load(items[:4], g, [jrc.bands["occurrence"]], resampling="nearest")[jrc.bands["occurrence"]]
            exclude = (occ >= 80) & (occ <= 100)
            ev = {"data": [{**_data_entry(jrc, items[0]), "role": "permanent water (occurrence of 80 % or more)"}]}
            ctx.evidence["notes"].append("Permanent water (JRC occurrence of 80 % or more) never counts as flood.")
    spec = ChangeSpec(direction=p.direction, threshold=p.threshold, optical=p.optical, min_slope_deg=p.min_slope_deg, min_patch_px=int(p.min_patch_m2 / (g.resolution**2)), measure_label=p.measure_label, exclude=exclude)
    sensors = [{"platform": s["meta"].get("platform", ""), "collection": s["meta"].get("collection", ""), "baseline": s["meta"].get("baseline"), "harmonised_by": s["meta"].get("harmonised_by")} for s in (before_stack, after_stack)]
    state = ChangeState(di(before, before_stack), di(after, after_stack), grid["mask"], grid["pixel_km2"], spec, terrain.get("dem"), g.resolution, region["area_km2"], sensors)
    state.dem_error = terrain.get("error")
    return {"change": state, "_evidence": ev}


class CheckParams(P):
    pass


def _check_tool(n: int, cid: str):
    t = ToolSpec(f"T-{22 + n}", f"Check {cid}", "Check", f"{CHECK_NAMES[cid]} ({cid})", f"Check {CHECK_NAMES[cid].lower()} ({cid})", CheckParams, {"change": "change_state"}, {"change": "change_state"}, seconds=2 if cid == "CC-2" else 0.2, cacheable=False)

    def run(ctx: RunContext, p: CheckParams, change):
        o = change.run_check(cid)
        if cid == "CC-2" and o.status == "could_not_run" and getattr(change, "dem_error", None):
            o.detail["error"] = change.dem_error
        ctx.emit({"type": "check_finished", "check": o.to_dict()})
        return {"change": change}

    tool(t)(run)


for _n, _cid in enumerate(["CC-1", "CC-2", "CC-3", "CC-4", "CC-5", "CC-6", "CC-7", "CC-8"], start=1):
    _check_tool(_n, _cid)


# ---------- Present ----------


class LayerParams(P):
    title: str = "Change"


@tool(ToolSpec("T-31", "Map layer", "Present", "Style and publish a raster or vector as a Layer", "Publish the map layers", LayerParams, {"change": "change_state", "grid": "grid", "difference": "raster"}, {"outputs": "outputs"}, seconds=4, cacheable=False))
def map_layer(ctx: RunContext, p: LayerParams, change, grid, difference):
    final = change.finalize()
    g = Grid.from_dict(grid["grid"])
    s = store()
    base = f"projects/{ctx.project_id}/results/{ctx.result_id}"
    m = final.masks
    cls = np.zeros((g.height, g.width), "uint8")
    cls[m["opposite"]] = 3
    cls[m["explained"]] = 2
    cls[m["unconfounded"]] = 1
    cmap = "change" if change.spec.direction == "decrease" else "change_increase"
    layers = []

    def add(kind, title, key, style):
        layer = {"kind": kind, "title": title, "key": key, "style": style}
        layers.append(layer)
        ctx.layer(layer)

    add("result", f"{p.title}, after checks", out.write_cog(s, f"{base}/change.tif", g, cls, "uint8", nodata=0), {"type": "classes", "map": cmap})
    dmax = float(np.nanpercentile(np.abs(difference[grid["mask"]]), 98)) if np.isfinite(difference[grid["mask"]]).any() else 1.0
    add("difference", "Index difference (after − before)", out.write_cog(s, f"{base}/difference.tif", g, np.where(grid["mask"], difference, np.nan).astype("float32"), "float32", nodata=float("nan"), resampling="average"), {"type": "diverging", "range": [-dmax, dmax], "colormap": "rdbu"})
    for cid_key in ("cc-1", "cc-2", "cc-6"):
        if cid_key in m:
            add("mask", f"Where {CHECK_NAMES[cid_key.upper()].lower()} applies ({cid_key.upper()})", out.write_cog(s, f"{base}/mask-{cid_key}.tif", g, (m[cid_key] & grid["mask"]).astype("uint8"), "uint8", nodata=0), {"type": "classes", "map": "mask", "check": cid_key.upper()})
    add("mask", "No valid data", out.write_cog(s, f"{base}/mask-cc-5.tif", g, m["excluded"].astype("uint8"), "uint8", nodata=0), {"type": "classes", "map": "excluded", "check": "CC-5"})
    return {"outputs": {"final": final, "layers": layers}}


class SliderParams(P):
    pass


@tool(ToolSpec("T-33", "Slider", "Present", "Before and after comparison view", "Prepare the before and after views", SliderParams, {"before": "stack", "after": "stack", "grid": "grid"}, {"slider": "slider"}, seconds=3, cacheable=False))
def slider(ctx: RunContext, p: SliderParams, before, after, grid):
    g = Grid.from_dict(grid["grid"])
    s = store()
    base = f"projects/{ctx.project_id}/results/{ctx.result_id}"
    res = {}
    for k, st in (("before", before), ("after", after)):
        if not all(b in st["bands"] for b in ("red", "green", "blue")):
            continue
        layer = {"kind": "true_colour", "title": f"True colour, {st['meta']['date']}", "key": out.write_cog(s, f"{base}/rgb-{k}.tif", g, out.true_colour(st["bands"]), "uint8", nodata=0, resampling="average"), "style": {"type": "rgb"}, "period": k, "date": st["meta"]["date"]}
        res[k] = layer
        ctx.layer(layer)
    return {"slider": res}


declare(ToolSpec("T-32", "Chart", "Present", "Line, bar or partition chart from a table", "Draw the partition chart", P))
declare(ToolSpec("T-34", "3D view", "Present", "Terrain mesh with draped layer", "Prepare the 3D terrain view", P))
class FormulaParams(P):
    tool_id: str
    tool_version: int = 1
    name: str = "Formula"
    expression: str
    constants: dict[str, float] = Field(default_factory=dict)
    inputs: list[dict] = Field(default_factory=list, description="[{alias, s2, landsat}] band mapping")
    period: Period = "before"


@tool(ToolSpec("T-11", "Formula", "Measure", "Evaluate a formula Tool expression", "Compute {name} for the {period} scene", FormulaParams, {"stack": "stack"}, {"index": "raster"}, seconds=1))
def formula_step(ctx: RunContext, p: FormulaParams, stack):
    from icurus.engine.formula import FormulaError, evaluate

    coll = cat.COLLECTIONS.get(stack["meta"].get("collection", ""), None)
    code_to_std = {v: k for k, v in coll.bands.items()} if coll else {}
    bands = {}
    for i in p.inputs:
        code = i.get("landsat") if (coll and coll.id == "landsat-c2-l2") else i.get("s2")
        std = code_to_std.get(code) or i.get("standard") or i["alias"]
        if std not in stack["bands"]:
            raise EngineError("plan_invalid", f"{p.name} needs band {code or std} ({i['alias']}), which this scene does not have.")
        bands[i["alias"]] = stack["bands"][std]
    try:
        return {"index": evaluate(p.expression, bands, p.constants), "_evidence": {"notes": [f"{p.name} (formula Tool {p.tool_id} v{p.tool_version}): {p.expression}"]}}
    except FormulaError as e:
        raise EngineError("plan_invalid", f"{p.name}: {e.message}") from e
declare(ToolSpec("T-15", "Time series", "Measure", "Index value per date over a range", "Measure the index per date", P))


class BandParams(P):
    band: str = "vv"


@tool(ToolSpec("T-35", "Select band", "Prepare", "Take one band from a stack as a raster", "Use the {band} band", BandParams, {"stack": "stack"}, {"band": "raster"}, seconds=0.1))
def select_band(ctx: RunContext, p: BandParams, stack):
    if p.band not in stack["bands"]:
        raise EngineError("plan_invalid", f"The scene has no {p.band} band.")
    return {"band": stack["bands"][p.band]}
