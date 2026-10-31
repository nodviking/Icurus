"""Atmosphere (spec p. 45): the NOAA heat index (Rothfusz regression with the NWS adjustments)."""

from __future__ import annotations

import math
from itertools import pairwise

from icurus.algorithms import q, register


def heat_index_f(t_f: float, rh: float) -> float:
    """NWS algorithm: the simple formula below 80 F, else Rothfusz with two adjustments."""
    simple = 0.5 * (t_f + 61.0 + (t_f - 68.0) * 1.2 + rh * 0.094)
    if (simple + t_f) / 2 < 80:
        return simple
    hi = -42.379 + 2.04901523 * t_f + 10.14333127 * rh - 0.22475541 * t_f * rh - 0.00683783 * t_f * t_f - 0.05481717 * rh * rh + 0.00122874 * t_f * t_f * rh + 0.00085282 * t_f * rh * rh - 0.00000199 * t_f * t_f * rh * rh
    if rh < 13 and 80 <= t_f <= 112:
        hi -= ((13 - rh) / 4) * math.sqrt((17 - abs(t_f - 95.0)) / 17)
    elif rh > 85 and 80 <= t_f <= 87:
        hi += ((rh - 85) / 10) * ((87 - t_f) / 5)
    return hi


def heat_index_c(t_c: float, rh: float) -> float:
    return (heat_index_f(t_c * 9 / 5 + 32, rh) - 32) * 5 / 9


@register("algo.heat_index")
def run_heat_index(inputs: list[dict], params: dict) -> dict:
    d = inputs[0]
    v = d["variables"]
    tk = params.get("temperature", "temperature_2m_max" if "temperature_2m_max" in v else "temperature_2m")
    hk = params.get("humidity", "relative_humidity_2m_mean" if "relative_humidity_2m_mean" in v else "relative_humidity_2m")
    if v[tk]["unit"] != "degC":
        raise ValueError("temperature must be in degC")
    out = [heat_index_c(t, h) if t is not None and h is not None else None for t, h in zip(v[tk]["values"], v[hk]["values"], strict=True)]
    peak = max((x for x in out if x is not None), default=None)
    i = out.index(peak) if peak is not None else None
    return {"kind": "point_timeseries", "times": d["times"], "variables": {"heat_index": {"values": out, "unit": "degC"}}, "lat": d.get("lat"), "lon": d.get("lon"), "quantities": {"peak_heat_index": q(peak, "degC", at=d["times"][i] if i is not None else None)}}


# ---------- wind rose (p. 45) ----------

SECTORS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
SPEED_BINS = [0, 2, 4, 6, 8, 10, 15]  # m/s


def wind_rose(speed: list, direction: list, bins: list[float] = SPEED_BINS) -> list[list[float]]:
    """Share of the time in each of 16 sectors (centred on N, 22.5 degrees wide) by speed bin."""
    counts = [[0] * len(bins) for _ in SECTORS]
    n = 0
    for s, d in zip(speed, direction, strict=True):
        if s is None or d is None:
            continue
        k = int(((d % 360) + 11.25) // 22.5) % 16
        b = max(i for i, lo in enumerate(bins) if s >= lo)
        counts[k][b] += 1
        n += 1
    return [[c / n if n else 0.0 for c in row] for row in counts]


@register("algo.wind_rose")
def run_wind_rose(inputs: list[dict], params: dict) -> dict:
    v = inputs[0]["variables"]
    sk = next(k for k in v if k.startswith("wind_speed"))
    dk = next(k for k in v if k.startswith("wind_direction"))
    if v[sk]["unit"] != "m/s":
        raise ValueError("wind speed must be in m/s")
    rose = wind_rose(v[sk]["values"], v[dk]["values"])
    share = [sum(r) for r in rose]
    k = max(range(16), key=lambda i: share[i])
    speeds = [x for x in v[sk]["values"] if x is not None]
    labels = [f"{lo} to {hi} m/s" for lo, hi in pairwise(SPEED_BINS)] + [f"{SPEED_BINS[-1]} m/s and above"]
    return {"kind": "distribution", "quantities": {"prevailing_direction": q(SECTORS[k], "1"), "prevailing_share": q(share[k], "1"), "mean_speed": q(sum(speeds) / len(speeds) if speeds else None, "m/s"), "calm_share": q(sum(r[0] for r in rose), "1")}, "bins": [[SECTORS[i], *rose[i]] for i in range(16)], "bin_columns": ["sector", *labels]}


# ---------- air quality category (p. 45) ----------

# PM2.5 24-hour breakpoints (ug/m3) and index ranges: US EPA (2024 revision) and India CPCB
PM25 = {
    "US EPA": [(0.0, 9.0, 0, 50, "Good"), (9.1, 35.4, 51, 100, "Moderate"), (35.5, 55.4, 101, 150, "Unhealthy for sensitive groups"), (55.5, 125.4, 151, 200, "Unhealthy"), (125.5, 225.4, 201, 300, "Very unhealthy"), (225.5, 325.4, 301, 500, "Hazardous")],
    "CPCB India": [(0.0, 30.0, 0, 50, "Good"), (31.0, 60.0, 51, 100, "Satisfactory"), (61.0, 90.0, 101, 200, "Moderately polluted"), (91.0, 120.0, 201, 300, "Poor"), (121.0, 250.0, 301, 400, "Very poor"), (251.0, 380.0, 401, 500, "Severe")],
}


def aqi(pm25: float, standard: str) -> tuple[int, str]:
    """Linear interpolation inside the breakpoint band; values above the top band take 500."""
    c = math.floor(pm25 * 10) / 10 if standard == "US EPA" else round(pm25)
    for lo, hi, ilo, ihi, name in PM25[standard]:
        if c <= hi:
            c = max(c, lo)
            return round((ihi - ilo) / (hi - lo) * (c - lo) + ilo), name
    return 500, PM25[standard][-1][4]


@register("algo.aqi_category")
def run_aqi_category(inputs: list[dict], params: dict) -> dict:
    d = inputs[0]
    pm = d["variables"]["pm2_5"]["values"]
    standard = "CPCB India" if params.get("country") == "IN" else "US EPA"
    last = [x for x in pm[-24:] if x is not None]
    if not last:
        raise ValueError("no PM2.5 values in the last 24 hours")
    mean = sum(last) / len(last)
    index, name = aqi(mean, standard)
    return {"kind": "category", "quantities": {"aqi": q(index, "1"), "category": q(name, "1"), "pm25_24h_mean": q(mean, "ug/m^3")}, "standard": standard, "categories": {name: 1.0}}
