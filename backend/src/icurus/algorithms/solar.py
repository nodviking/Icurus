"""Sun and space weather (spec p. 44): flare class from GOES flux, the NOAA scales, and storm rank."""

from __future__ import annotations

import math

from icurus.algorithms import q, register
from icurus.algorithms.events import threshold_events

LETTERS = [("A", 1e-8), ("B", 1e-7), ("C", 1e-6), ("M", 1e-5), ("X", 1e-4)]
G_SCALE = [(9, "G5", "extreme"), (8, "G4", "severe"), (7, "G3", "strong"), (6, "G2", "moderate"), (5, "G1", "minor")]
R_SCALE = [(2e-3, "R5", "extreme"), (1e-3, "R4", "severe"), (1e-4, "R3", "strong"), (5e-5, "R2", "moderate"), (1e-5, "R1", "minor")]
S_SCALE = [(1e5, "S5", "extreme"), (1e4, "S4", "severe"), (1e3, "S3", "strong"), (1e2, "S2", "moderate"), (10, "S1", "minor")]


def flare_class(flux_w_m2: float) -> str:
    """3.2e-5 W/m^2 is M3.2; X continues above X9.9 (X20 is 2e-3)."""
    if flux_w_m2 <= 0 or not math.isfinite(flux_w_m2):
        raise ValueError("flux must be positive")
    letter, base = LETTERS[0]
    for lt, b in LETTERS:
        if flux_w_m2 >= b:
            letter, base = lt, b
    return f"{letter}{math.floor(flux_w_m2 / base * 10 + 1e-9) / 10:.1f}"


def _scale(value: float, table) -> tuple[str | None, str | None]:
    for th, code, word in table:
        if value >= th - 1e-9:
            return code, word
    return None, None


def g_scale(kp: float) -> tuple[str | None, str | None]:
    return _scale(kp, G_SCALE)


def r_scale(flux: float) -> tuple[str | None, str | None]:
    return _scale(flux, R_SCALE)


def s_scale(pfu: float) -> tuple[str | None, str | None]:
    return _scale(pfu, S_SCALE)


@register("algo.flare_class")
def run_flare_class(inputs: list[dict], params: dict) -> dict:
    d = inputs[0]
    min_class = params.get("min_flux", 1e-5)  # M1 by default
    ev = threshold_events(d["times"], d["values"], min_class, 1)
    for e in ev:
        e["class"] = flare_class(e["peak_value"])
    peak = max((v for v in d["values"] if v is not None), default=None)
    return {"kind": "event_list", "events": ev, "quantities": {"flare_count": q(len(ev), "count"), "peak_flux": q(peak, "W/m^2"), "peak_class": q(flare_class(peak) if peak else None, "category")}}


@register("algo.noaa_scales")
def run_noaa_scales(inputs: list[dict], params: dict) -> dict:
    d = inputs[0]
    vals = [v for v in d["values"] if v is not None]
    if not vals:
        raise ValueError("no values to classify")
    peak = max(vals)
    i = d["values"].index(peak)
    m = d.get("measurand")
    if m == "kp":
        code, word = g_scale(peak)
        scale = "geomagnetic storm"
    elif m == "xray_flux":
        code, word = r_scale(peak)
        scale = "radio blackout"
    elif m in ("proton_flux", "pfu"):
        code, word = s_scale(peak)
        scale = "solar radiation storm"
    else:
        raise ValueError(f"no NOAA scale for {m}")
    return {"kind": "category", "quantities": {"scale": q(code or "none", "category", word=word or "below the scale", scale=scale), "peak": q(peak, d.get("unit", "1"), at=d["times"][i])}}


@register("algo.storm_rank")
def run_storm_rank(inputs: list[dict], params: dict) -> dict:
    """inputs[0]: the storm window; inputs[1]: the record (for example the GFZ Kp series since
    1932). Rank of the storm's peak among the record's daily peaks; ties share a rank."""
    storm, record = inputs[0], inputs[1] if len(inputs) > 1 else None
    if record is None:
        raise ValueError("ranking needs the record")
    peak = max(v for v in storm["values"] if v is not None)
    days: dict[str, float] = {}
    storm_days = {t[:10] for t in storm["times"]}
    for t, v in zip(record["times"], record["values"], strict=True):
        if v is not None and t[:10] not in storm_days:
            days[t[:10]] = max(days.get(t[:10], -1e9), v)
    since = params.get("since")
    at_least = sorted((d for d, v in days.items() if v >= peak - 1e-9 and (since is None or d >= since)), reverse=True)
    last_as_strong = at_least[0] if at_least else None
    rank = 1 + sum(1 for d, v in days.items() if v > peak + 1e-9 and (since is None or d >= since))
    first_day = min(record["times"])[:10]
    return {"kind": "rank", "quantities": {"peak": q(peak, storm.get("unit", "1")), "rank": q(rank, "1"), "days_at_least_as_strong": q(len(at_least), "count")}, "last_as_strong": last_as_strong, "record_start": first_day, "record_days": len(days)}


# ---------- solar wind dynamic pressure (p. 44) ----------


def dynamic_pressure(n_cm3: float, v_kms: float) -> float:
    """P = 1.6726e-6 n v^2 nPa, n in cm^-3 and v in km/s (protons only)."""
    return 1.6726e-6 * n_cm3 * v_kms * v_kms


@register("algo.dynamic_pressure")
def run_dynamic_pressure(inputs: list[dict], params: dict) -> dict:
    d = inputs[0]
    v, n = d["variables"]["speed"], d["variables"]["density"]
    if v["unit"] != "km/s" or n["unit"] not in ("1/cm^3", "cm^-3"):
        raise ValueError("dynamic pressure needs speed in km/s and density in 1/cm^3")
    p = [dynamic_pressure(a, b) if a is not None and b is not None else None for a, b in zip(n["values"], v["values"], strict=True)]
    vals = [(t, x) for t, x in zip(d["times"], p, strict=True) if x is not None]
    peak = max(vals, key=lambda r: r[1], default=(None, None))
    return {"kind": "point_timeseries", "times": d["times"], "variables": {"dynamic_pressure": {"values": p, "unit": "nPa"}}, "lat": d.get("lat"), "lon": d.get("lon"), "quantities": {"peak_dynamic_pressure": q(peak[1], "nPa", at=peak[0]), "latest_dynamic_pressure": q(vals[-1][1] if vals else None, "nPa", at=vals[-1][0] if vals else None)}}
