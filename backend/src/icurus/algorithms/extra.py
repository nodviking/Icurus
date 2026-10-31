"""Algorithms §13 describes that the 84-row registry leaves out (G-4, registry rows 85 to 92):
lunar distance, absolute magnitude, physical size, wave climate, a WBGT estimate, precipitation
statistics and warming stripes. algo.associate_picks waits for PhaseNet picks from Cosmos."""

from __future__ import annotations

import math

import numpy as np

from icurus.algorithms import q, register
from icurus.algorithms.planetary_geo import moon_distance_km

# ---------- lunar geometry (p. 44) ----------


@register("algo.selenographic_distance")
def run_selenographic_distance(inputs: list[dict], params: dict) -> dict:
    """From the target to a second feature or position given as params["to"]."""
    a = (params.get("target") or {}).get("coordinates") or {}
    b = params.get("to") or {}
    b = b.get("coordinates", b)
    if not {"latitude", "longitude"} <= set(a) or not {"latitude", "longitude"} <= set(b):
        raise ValueError("lunar distance needs two selenographic positions")
    return {"kind": "scalar", "quantities": {"distance": q(moon_distance_km(a["latitude"], a["longitude"], b["latitude"], b["longitude"]), "km")}}


# ---------- absolute magnitude and physical size (p. 44) ----------


def absolute_magnitude(m: float, d_pc: float, extinction: float = 0.0) -> float:
    """M = m - 5 log10(d / 10 pc) - A."""
    return m - 5 * math.log10(d_pc / 10) - extinction


def physical_size_kpc(theta_arcsec: float, d_mpc: float) -> float:
    """D = theta d for small angles: arcseconds to radians times the distance."""
    return math.radians(theta_arcsec / 3600) * d_mpc * 1000


@register("algo.absolute_magnitude")
def run_absolute_magnitude(inputs: list[dict], params: dict) -> dict:
    s = inputs[0]["sources"][0] if inputs[0].get("sources") else inputs[0]
    m = float(params.get("apparent_magnitude", s.get("phot_g_mean_mag")))
    dist = inputs[1]["quantities"]["distance"] if len(inputs) > 1 else None
    d = float(params.get("distance_pc") or (dist or {}).get("value") or 0)
    if d <= 0:
        raise ValueError("absolute magnitude needs a distance")
    a = float(params.get("extinction_mag", 0))
    mag = absolute_magnitude(m, d, a)
    out = {"absolute_magnitude": q(mag, "mag"), "apparent_magnitude": q(m, "mag"), "distance": q(d, "pc")}
    if dist and dist.get("uncertainty"):
        lo, hi = dist["uncertainty"]["low"], dist["uncertainty"]["high"]
        out["absolute_magnitude"] = q(mag, "mag", absolute_magnitude(m, hi, a), absolute_magnitude(m, lo, a))
    return {"kind": "scalar_with_uncertainty", "quantities": out, "notes": [] if a else ["No interstellar extinction applied (A = 0)."]}


@register("algo.angular_to_physical")
def run_angular_to_physical(inputs: list[dict], params: dict) -> dict:
    theta = float(params["angular_size_arcsec"])
    if "distance_mpc" in params:
        d_mpc, how = float(params["distance_mpc"]), "the given distance"
    elif "redshift" in params:  # low-redshift Hubble law, stated cosmology H0 = 70 km/s/Mpc
        d_mpc, how = 299792.458 * float(params["redshift"]) / 70.0, "redshift with H0 = 70 km/s/Mpc (valid for z below about 0.1)"
    else:
        raise ValueError("physical size needs a distance or a redshift")
    return {"kind": "scalar", "quantities": {"physical_size": q(physical_size_kpc(theta, d_mpc), "kpc"), "distance": q(d_mpc, "Mpc")}, "notes": [f"Distance from {how}."]}


# ---------- wave climate (p. 45) ----------


@register("algo.wave_stats")
def run_wave_stats(inputs: list[dict], params: dict) -> dict:
    d = inputs[0]
    h = d["variables"]["wave_height"]
    vals = np.array([x for x in h["values"] if x is not None], dtype=float)
    if not len(vals):
        raise ValueError("no wave heights")
    thr = float(params.get("threshold_m", 2.5))
    exceed_days = len({t[:10] for t, x in zip(d["times"], h["values"], strict=True) if x is not None and x > thr})
    return {"kind": "scalar_with_uncertainty", "quantities": {"hs_mean": q(float(vals.mean()), "m"), "hs_p50": q(float(np.percentile(vals, 50)), "m"), "hs_p90": q(float(np.percentile(vals, 90)), "m"), "hs_p99": q(float(np.percentile(vals, 99)), "m"), "hs_max": q(float(vals.max()), "m"), "days_above_threshold": q(exceed_days, "count")}, "threshold": {"value": thr, "unit": "m"}}


# ---------- WBGT estimate (p. 45) ----------


def wbgt_estimate(t_c: float, rh: float) -> float:
    """The Australian Bureau of Meteorology approximation for shade and light wind:
    WBGT = 0.567 T + 0.393 e + 3.94, e the vapour pressure in hPa. An estimate only."""
    e = rh / 100 * 6.105 * math.exp(17.27 * t_c / (237.7 + t_c))
    return 0.567 * t_c + 0.393 * e + 3.94


@register("algo.wbgt_estimate")
def run_wbgt_estimate(inputs: list[dict], params: dict) -> dict:
    d = inputs[0]
    v = d["variables"]
    tk = "temperature_2m_max" if "temperature_2m_max" in v else "temperature_2m"
    hk = "relative_humidity_2m_mean" if "relative_humidity_2m_mean" in v else "relative_humidity_2m"
    out = [wbgt_estimate(t, h) if t is not None and h is not None else None for t, h in zip(v[tk]["values"], v[hk]["values"], strict=True)]
    peak = max((x for x in out if x is not None), default=None)
    return {"kind": "point_timeseries", "times": d["times"], "variables": {"wbgt_estimate": {"values": out, "unit": "degC"}}, "lat": d.get("lat"), "lon": d.get("lon"), "quantities": {"peak_wbgt_estimate": q(peak, "degC")}, "notes": ["WBGT is estimated from temperature and humidity (shade, light wind), not measured."]}


# ---------- precipitation statistics (p. 45) ----------


def longest_dry_spell(values: list[float | None], wet_mm: float) -> int:
    best = run = 0
    for v in values:
        run = run + 1 if v is not None and v < wet_mm else 0
        best = max(best, run)
    return best


@register("algo.precip_stats")
def run_precip_stats(inputs: list[dict], params: dict) -> dict:
    d = inputs[0]
    k = next(x for x in d["variables"] if "precip" in x)
    vals = d["variables"][k]["values"]
    wet = float(params.get("wet_day_mm", 1.0))
    ok = [x for x in vals if x is not None]
    wet_days = [x for x in ok if x >= wet]
    return {
        "kind": "scalar_with_uncertainty",
        "quantities": {
            "total": q(sum(ok), "mm"),
            "wet_day_share": q(len(wet_days) / len(ok) if ok else None, "1"),
            "wet_days": q(len(wet_days), "count"),
            "intensity_p50": q(float(np.percentile(wet_days, 50)) if wet_days else None, "mm"),
            "intensity_p95": q(float(np.percentile(wet_days, 95)) if wet_days else None, "mm"),
            "max_daily": q(max(ok) if ok else None, "mm"),
            "longest_dry_spell": q(longest_dry_spell(vals, wet), "count"),
        },
        "wet_day_mm": wet,
    }


# ---------- warming stripes (p. 45) ----------


@register("algo.stripes")
def run_stripes(inputs: list[dict], params: dict) -> dict:
    """Annual means as anomalies from the baseline; always paired with the numeric trend."""
    from icurus.algorithms.trend import _series, mann_kendall, sen_slope

    times, values, unit, measurand = _series(inputs)
    years: dict[int, list[float]] = {}
    for t, v in zip(times, values, strict=True):
        if v is not None:
            years.setdefault(int(t[:4]), []).append(v)
    annual = {y: sum(v) / len(v) for y, v in sorted(years.items())}
    b0, b1 = params.get("baseline", (1991, 2020))
    base = [v for y, v in annual.items() if b0 <= y <= b1] or list(annual.values())
    mean = sum(base) / len(base)
    rows = [[y, v - mean] for y, v in annual.items()]
    med, lo, hi = sen_slope([r[1] for r in rows])
    mk = mann_kendall([r[1] for r in rows])
    du = unit if unit.startswith("delta_") else f"delta_{unit}"
    return {"kind": "index_series", "times": [f"{y}-01-01T00:00:00Z" for y, _ in rows], "values": [r[1] for r in rows], "unit": du, "measurand": measurand, "periods": [{"label": str(y), "value": a} for y, a in rows], "quantities": {"trend": q(med * 10, f"{du}/decade", lo * 10, hi * 10), "p_value": q(mk.p, "1"), "warmest_year": q(max(rows, key=lambda r: r[1])[0], "1"), "years": q(len(rows), "count")}, "baseline": {"start": b0, "end": b1}}
