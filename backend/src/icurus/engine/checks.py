"""Confounder checks CC-1 to CC-8 (ICU-VIS-001 §8.2 to §8.9) and the terrain arithmetic they need.

Every check is deterministic numpy on aligned arrays. Thresholds are provisional (OQ-9) and live in
THRESHOLDS so that the Methods pages and the Evidence card quote the same numbers the code uses.
"""

from __future__ import annotations

import math
from datetime import date

import numpy as np
from scipy import ndimage

from icurus.engine.trust import CheckOutcome, band

THRESHOLDS = {
    "CC-1": {"warn": 0.05, "fail": 0.25, "dilation_px": 3, "scl_classes": [3, 8, 9, 10]},
    "CC-2": {"low_cos_i": 0.15, "delta_cos_i": 0.15, "slope_deg": 10.0, "min_sloped_share": 0.05, "warn": 0.05, "fail": 0.40},
    "CC-3": {"warn_days": 30, "fail_days": 60},
    "CC-5": {"warn": 0.90, "fail": 0.50, "min_pixels": 1000},
    "CC-6": {"ndsi": 0.4, "warn": 0.02, "fail": 0.15, "scl_class": 11},
}


def pct(x: float) -> str:
    if 0 < x < 0.01:
        return "under 1 %"
    return f"{round(x * 100)} %"


# ---------- terrain (T-17 to T-20) ----------


def slope_aspect(dem: np.ndarray, res: float) -> tuple[np.ndarray, np.ndarray]:
    """Slope (radians) and aspect (radians clockwise from north, direction the slope faces) from a
    north-up DEM with square pixels of `res` metres."""
    dz_drow, dz_dcol = np.gradient(dem.astype("float64"), res)
    dzdx = dz_dcol  # east
    dzdy = -dz_drow  # north (rows run south)
    slope = np.arctan(np.hypot(dzdx, dzdy))
    aspect = np.mod(np.arctan2(-dzdx, -dzdy), 2 * math.pi)
    return slope, aspect


def cos_incidence(slope: np.ndarray, aspect: np.ndarray, sun_zenith_deg: float, sun_azimuth_deg: float) -> np.ndarray:
    """cos i = cos θz cos S + sin θz sin S cos(φs − ψ)  (ICU-VIS-001 §8.3)."""
    z = math.radians(sun_zenith_deg)
    a = math.radians(sun_azimuth_deg)
    return math.cos(z) * np.cos(slope) + math.sin(z) * np.sin(slope) * np.cos(a - aspect)


def cast_shadow(dem: np.ndarray, res: float, sun_zenith_deg: float, sun_azimuth_deg: float, max_distance_m: float = 6000.0) -> np.ndarray:
    """Line-of-sight terrain shadow: a pixel is shadowed if, marching towards the sun, the terrain
    rises above the sun ray from that pixel (T-20)."""
    elev = math.radians(90 - sun_zenith_deg)
    if elev <= 0:
        return np.ones(dem.shape, bool)
    tan_e = math.tan(elev)
    az = math.radians(sun_azimuth_deg)
    # unit step towards the sun in pixel units (east = +col, north = -row)
    dc, dr = math.sin(az), -math.cos(az)
    h = np.nan_to_num(dem.astype("float64"), nan=-1e9)
    shadow = np.zeros(dem.shape, bool)
    rows, cols = np.indices(dem.shape)
    n = int(max_distance_m / res)
    stride = max(1, n // 400)  # bounded work for large distances
    for k in range(1, n + 1, stride):
        r = np.rint(rows + dr * k).astype(int)
        c = np.rint(cols + dc * k).astype(int)
        inside = (r >= 0) & (r < dem.shape[0]) & (c >= 0) & (c < dem.shape[1])
        if not inside.any():
            break
        ray = h + k * res * tan_e
        hit = np.zeros(dem.shape, bool)
        hit[inside] = h[r[inside], c[inside]] > ray[inside]
        shadow |= hit
    return shadow


# ---------- CC-1 cloud ----------


def cc1_cloud(scl_a: np.ndarray, scl_b: np.ndarray | None, region: np.ndarray) -> tuple[CheckOutcome, np.ndarray]:
    t = THRESHOLDS["CC-1"]
    m = np.isin(scl_a, t["scl_classes"])
    if scl_b is not None:
        m |= np.isin(scl_b, t["scl_classes"])
    m = ndimage.binary_dilation(m, iterations=t["dilation_px"]) & region
    share = float(m.sum() / max(region.sum(), 1))
    status = band(share, t["warn"], t["fail"])
    reason = f"Clouds or their shadows cover {pct(share)} of the Region on at least one date." if share > 0 else "No cloud or cloud shadow over the Region."
    return CheckOutcome("CC-1", status, reason, affected_share=share, detail={"dilation_px": t["dilation_px"], "classes": t["scl_classes"]}), m


# ---------- CC-2 terrain ----------


def cc2_terrain(
    slope: np.ndarray, cos_a: np.ndarray, cos_b: np.ndarray | None, shadow_a: np.ndarray, shadow_b: np.ndarray | None, region: np.ndarray, changed: np.ndarray, pixel_km2: np.ndarray
) -> tuple[CheckOutcome, np.ndarray]:
    t = THRESHOLDS["CC-2"]
    sloped = (np.degrees(slope) > t["slope_deg"]) & region
    sloped_share = float(sloped.sum() / max(region.sum(), 1))
    if sloped_share < t["min_sloped_share"]:
        return CheckOutcome("CC-2", "not_applicable", f"Only {pct(sloped_share)} of the Region is steeper than {t['slope_deg']:.0f}°, so sun angle cannot explain the change.", affected_share=0.0, detail={"sloped_share": sloped_share}), np.zeros(region.shape, bool)
    # illumination conditions apply on slopes (on flat ground a ratio index cancels a uniform
    # change in sun height); cast shadow applies wherever it falls
    steep = np.degrees(slope) > t["slope_deg"]
    illum = cos_a < t["low_cos_i"]
    if cos_b is not None:
        illum |= cos_b < t["low_cos_i"]
        illum |= np.abs(cos_b - cos_a) >= t["delta_cos_i"]
    flag = (illum & steep) | shadow_a
    if shadow_b is not None:
        flag |= shadow_b
    flag &= region
    n_changed = int(changed.sum())
    hit = flag & changed
    share = float(hit.sum() / n_changed) if n_changed else 0.0
    status = band(share, t["warn"], t["fail"])
    reason = (
        f"{pct(share)} of the change is on slopes where the sun angle changed between the two dates or that lie in terrain shadow."
        if share > 0
        else "The change is not on slopes affected by sun angle or terrain shadow."
    )
    return CheckOutcome("CC-2", status, reason, affected_share=share, explained_km2=float(pixel_km2[hit].sum()), detail={"sloped_share": sloped_share, "flagged_region_share": float(flag.sum() / max(region.sum(), 1))}), flag


# ---------- CC-3 season ----------


def circular_doy_diff(a: date, b: date) -> int:
    da, db = a.timetuple().tm_yday, b.timetuple().tm_yday
    d = abs(da - db) % 365
    return min(d, 365 - d)


def cc3_season(a: date, b: date) -> CheckOutcome:
    t = THRESHOLDS["CC-3"]
    d = circular_doy_diff(a, b)
    status = "pass" if d < t["warn_days"] else "warn" if d <= t["fail_days"] else "fail"
    reason = f"The two dates are {d} days apart in the year."
    if status == "fail":
        reason += f" Choose dates in the same season, for example around {a.strftime('%d %b')} in both years."
    return CheckOutcome("CC-3", status, reason, detail={"days": d, "date_a": a.isoformat(), "date_b": b.isoformat()})


# ---------- CC-4 sensor ----------


def cc4_sensor(inputs: list[dict]) -> CheckOutcome:
    """`inputs`: {platform, collection, baseline, harmonised_by} per scene."""
    platforms = {i["platform"].lower().replace("sentinel-2a", "sentinel-2").replace("sentinel-2b", "sentinel-2").replace("sentinel-2c", "sentinel-2") for i in inputs}
    collections = {i["collection"] for i in inputs}
    rules = sorted({i["harmonised_by"] for i in inputs if i.get("harmonised_by")})
    baselines = sorted({str(i.get("baseline")) for i in inputs if i.get("baseline")})
    if len(collections) == 1 and len(platforms) == 1:
        if len(baselines) > 1 and not rules:
            return CheckOutcome("CC-4", "fail", f"Processing baselines {', '.join(baselines)} differ and no harmonisation rule applies.", detail={"baselines": baselines})
        reason = "All inputs come from the same sensor and processing."
        if rules:
            reason = f"Same sensor; processing differences were harmonised ({'; '.join(rules)})."
        return CheckOutcome("CC-4", "pass", reason, detail={"baselines": baselines, "rules": rules})
    return CheckOutcome("CC-4", "warn", f"Different sensors are compared ({', '.join(sorted(platforms))}) with a documented cross-calibration.", detail={"platforms": sorted(platforms), "rules": rules})


# ---------- CC-5 coverage ----------


def cc5_coverage(valid: np.ndarray, region: np.ndarray) -> CheckOutcome:
    t = THRESHOLDS["CC-5"]
    n_region = int(region.sum())
    n_valid = int((valid & region).sum())
    cov = n_valid / n_region if n_region else 0.0
    if cov < t["fail"] or n_valid < t["min_pixels"]:
        status = "fail"
    elif cov < t["warn"]:
        status = "warn"
    else:
        status = "pass"
    return CheckOutcome("CC-5", status, f"Valid data covers {pct(cov)} of the Region ({n_valid:,} pixels).".replace(",", " "), affected_share=1 - cov, detail={"coverage": cov, "valid_pixels": n_valid, "region_pixels": n_region})


# ---------- CC-6 snow ----------


def ndsi(green: np.ndarray, swir1: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        return (green - swir1) / (green + swir1)


def cc6_snow(snow_a: np.ndarray, snow_b: np.ndarray | None, changed: np.ndarray, already: np.ndarray, pixel_km2: np.ndarray) -> tuple[CheckOutcome, np.ndarray]:
    """`snow_*`: snow on that date (SCL 11 or NDSI above the threshold). Pixels already explained by
    an earlier check are not counted twice in the partition."""
    t = THRESHOLDS["CC-6"]
    snow = snow_a | (snow_b if snow_b is not None else False)
    n_changed = int(changed.sum())
    hit = snow & changed
    share = float(hit.sum() / n_changed) if n_changed else 0.0
    status = band(share, t["warn"], t["fail"])
    reason = f"{pct(share)} of the change is snow or ice on one date." if share > 0 else "No snow or ice where the change is."
    explained = hit & ~already
    return CheckOutcome("CC-6", status, reason, affected_share=share, explained_km2=float(pixel_km2[explained].sum()), detail={"ndsi_threshold": t["ndsi"]}), snow


# ---------- CC-7 model domain ----------


def cc7_model(model: dict | None, inputs: dict | None = None) -> CheckOutcome:
    if not model:
        return CheckOutcome("CC-7", "not_applicable", "No specialist model was used.")
    dom = model.get("domain", {})
    inputs = inputs or {}
    if inputs.get("sensor") and dom.get("sensors") and inputs["sensor"] not in dom["sensors"]:
        return CheckOutcome("CC-7", "fail", f"The model was trained on {', '.join(dom['sensors'])}, not {inputs['sensor']}.")
    notes = [n for n in dom.get("under_represented", []) if n in inputs.get("landscapes", [])]
    if notes:
        return CheckOutcome("CC-7", "warn", f"Inputs match the declared sensors and bands. {', '.join(notes).capitalize()} are under-represented in the training data.")
    return CheckOutcome("CC-7", "pass", "Inputs are inside the model's declared training domain.")


# ---------- CC-8 area integrity ----------


def cc8_integrity(parts: dict[str, np.ndarray], region: np.ndarray, pixel_km2: np.ndarray, region_polygon_km2: float) -> CheckOutcome:
    """The parts must cover the Region exactly once, in pixel counts and in km²."""
    total = np.zeros(region.shape, np.int32)
    for m in parts.values():
        total += (m & region).astype(np.int32)
    counts = {k: int((m & region).sum()) for k, m in parts.items()}
    areas = {k: float(pixel_km2[m & region].sum()) for k, m in parts.items()}
    region_px = int(region.sum())
    region_km2 = float(pixel_km2[region].sum())
    exact = bool((total[region] == 1).all()) and sum(counts.values()) == region_px
    close = math.isclose(sum(areas.values()), region_km2, rel_tol=1e-9, abs_tol=1e-9)
    detail = {"counts": counts, "areas_km2": areas, "region_pixels": region_px, "region_pixel_km2": region_km2, "region_polygon_km2": region_polygon_km2}
    if exact and close:
        return CheckOutcome("CC-8", "pass", "The parts add up exactly to the Region.", detail=detail)
    return CheckOutcome("CC-8", "fail", "The parts do not add up to the Region. This is a software fault.", detail=detail)
