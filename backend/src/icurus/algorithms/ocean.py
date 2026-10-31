"""Oceans and climate (spec p. 45): marine heatwaves (Hobday et al. 2016), the sea level trend with
seasonal harmonics removed, and the Standardised Precipitation Index."""

from __future__ import annotations

import math
from datetime import date

import numpy as np
from scipy import stats

from icurus.algorithms import q, register
from icurus.algorithms.trend import lag1


def area_mean_series(d: dict) -> tuple[list[str], list[float | None], str]:
    """A daily series from a point series or the cos-latitude weighted mean of a gridded field."""
    if "variables" in d:
        k = next(iter(d["variables"]))
        return d["times"], d["variables"][k]["values"], d["variables"][k]["unit"]
    if "lats" in d:
        g = np.array([[[np.nan if v is None else v for v in row] for row in t] for t in d["values"]], dtype=float)
        while g.ndim > 3:  # (T, depth, lat, lon): the surface level
            g = g[:, 0]
        w = np.cos(np.radians(np.array(d["lats"], dtype=float)))[None, :, None] * np.ones_like(g)
        w[~np.isfinite(g)] = 0
        num, den = np.nansum(np.nan_to_num(g) * w, axis=(1, 2)), w.sum(axis=(1, 2))
        return d["times"], [float(a / b) if b > 0 else None for a, b in zip(num, den, strict=True)], d["unit"]
    return d["times"], d["values"], d.get("unit", "1")


# ---------- marine heatwaves ----------


def _doy(day: date) -> int:
    """Day of year on a 366-day calendar, so 29 February has its own slot."""
    return (day - date(day.year, 1, 1)).days + (1 if day.month > 2 and not _leap(day.year) else 0)


def _leap(y: int) -> bool:
    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)


def climatology(days: list[date], values: list[float | None], baseline: tuple[int, int], window: int = 5, pct: float = 90) -> tuple[np.ndarray, np.ndarray]:
    """Mean and 90th percentile per day of year over the baseline, pooling +/- 5 days, then a
    31-day moving average (Hobday et al. 2016)."""
    pools: list[list[float]] = [[] for _ in range(366)]
    for d, v in zip(days, values, strict=True):
        if v is None or not baseline[0] <= d.year <= baseline[1]:
            continue
        k = _doy(d)
        for o in range(-window, window + 1):
            pools[(k + o) % 366].append(v)
    if sum(1 for p in pools if p) < 300:
        raise ValueError("the baseline does not cover the year")
    mean = np.array([np.mean(p) if p else np.nan for p in pools])
    thr = np.array([np.percentile(p, pct) if p else np.nan for p in pools])

    def smooth(a):
        ext = np.concatenate([a[-15:], a, a[:15]])
        return np.convolve(ext, np.ones(31) / 31, "valid")

    return smooth(mean), smooth(thr)


def marine_heatwaves(days: list[date], values: list[float | None], clim: np.ndarray, thr: np.ndarray, min_days: int = 5, max_gap: int = 2) -> list[dict]:
    above = [v is not None and v > thr[_doy(d)] for d, v in zip(days, values, strict=True)]
    runs, i = [], 0
    while i < len(above):
        if above[i]:
            j = i
            while j + 1 < len(above) and above[j + 1]:
                j += 1
            if j - i + 1 >= min_days:
                runs.append([i, j])
            i = j + 1
        else:
            i += 1
    merged: list[list[int]] = []
    for r in runs:  # gaps of 2 days or less between events join them
        if merged and r[0] - merged[-1][1] - 1 <= max_gap:
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    out = []
    for a, b in merged:
        seg = [(days[k], values[k], clim[_doy(days[k])], thr[_doy(days[k])]) for k in range(a, b + 1) if values[k] is not None]
        peak = max(seg, key=lambda s: s[1] - s[2])
        intensity = peak[1] - peak[2]
        diff = peak[3] - peak[2]
        ratio = intensity / diff if diff > 0 else 1
        cat = "I" if ratio < 2 else "II" if ratio < 3 else "III" if ratio < 4 else "IV"
        out.append({"start": days[a].isoformat(), "end": days[b].isoformat(), "duration_days": b - a + 1, "peak_time": peak[0].isoformat(), "max_intensity": intensity, "mean_intensity": float(np.mean([s[1] - s[2] for s in seg])), "cumulative_intensity": float(sum(s[1] - s[2] for s in seg)), "category": cat})
    return out


@register("algo.marine_heatwave")
def run_marine_heatwave(inputs: list[dict], params: dict) -> dict:
    times, values, unit = area_mean_series(inputs[0])
    days = [date.fromisoformat(t[:10]) for t in times]
    if len(inputs) > 1:  # a separate baseline record
        bt, bv, _ = area_mean_series(inputs[1])
        bdays = [date.fromisoformat(t[:10]) for t in bt]
    else:
        bdays, bv = days, values
    base = tuple(params.get("baseline", (1991, 2020)))
    if not any(base[0] <= d.year <= base[1] for d in bdays):
        base = (bdays[0].year, bdays[-1].year)
    clim, thr = climatology(bdays, bv, base)
    ev = marine_heatwaves(days, values, clim, thr, int(params.get("min_days", 5)))
    latest = next((v for v in reversed(values) if v is not None), None)
    anomaly = latest - clim[_doy(days[values.index(latest)])] if latest is not None else None
    worst = max(ev, key=lambda e: e["max_intensity"], default=None)
    return {
        "kind": "event_list",
        "events": ev,
        "quantities": {"event_count": q(len(ev), "count"), "days_in_heatwave": q(sum(e["duration_days"] for e in ev), "d"), "latest_anomaly": q(anomaly, f"delta_{unit}"), "max_intensity": q(worst["max_intensity"] if worst else None, f"delta_{unit}"), "highest_category": q(worst["category"] if worst else "none", "1")},
        "baseline": {"start": base[0], "end": base[1]},
        "series": {"times": times, "values": values, "unit": unit},
        "measurand": "sea_surface_temperature",
    }


# ---------- sea level trend ----------


def harmonic_trend(t_years: np.ndarray, y: np.ndarray) -> tuple[float, float, float]:
    """Least squares y = a + b t + annual and semiannual harmonics; the slope's standard error is
    inflated for lag-1 autocorrelation of the residuals (N_eff = N (1 - r) / (1 + r))."""
    w = 2 * np.pi * t_years
    X = np.column_stack([np.ones_like(t_years), t_years, np.sin(w), np.cos(w), np.sin(2 * w), np.cos(2 * w)])
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    res = y - X @ beta
    n, p = len(y), X.shape[1]
    r = max(0.0, lag1(res))
    neff = max(p + 1.0, n * (1 - r) / (1 + r))
    s2 = (res @ res) / (neff - p)
    cov = s2 * np.linalg.inv(X.T @ X) * (n / neff)
    return float(beta[1]), float(math.sqrt(cov[1, 1])), r


@register("algo.sea_level_trend")
def run_sea_level_trend(inputs: list[dict], params: dict) -> dict:
    times, values, unit = area_mean_series(inputs[0])
    keep = [(t, v) for t, v in zip(times, values, strict=True) if v is not None]
    if len(keep) < 24:
        raise ValueError("a sea level trend needs at least 24 values")
    t0 = np.datetime64(keep[0][0][:10])
    ty = np.array([(np.datetime64(t[:10]) - t0).astype(float) / 365.25 for t, _ in keep])
    scale = {"m": 1000.0, "cm": 10.0, "mm": 1.0}.get(unit, 1.0)
    y = np.array([v for _, v in keep]) * scale
    slope, se, r = harmonic_trend(ty, y)
    return {"kind": "trend_estimate", "measurand": "sea_level", "quantities": {"slope": q(slope, "mm/yr", slope - 1.96 * se, slope + 1.96 * se), "n": q(len(keep), "count"), "lag1_autocorrelation": q(round(r, 4), "1"), "span": q(round(float(ty[-1]), 2), "yr")}, "per": "year", "input_unit": unit}


# ---------- SPI ----------


def monthly_sums(times: list[str], values: list[float | None]) -> tuple[list[str], list[float | None]]:
    acc: dict[str, list[float]] = {}
    for t, v in zip(times, values, strict=True):
        if v is not None:
            acc.setdefault(t[:7], []).append(v)
    keys = sorted(acc)
    return [k + "-01T00:00:00Z" for k in keys], [sum(acc[k]) for k in keys]


def spi(monthly: list[float | None], months: list[int], scale: int = 3) -> list[float | None]:
    """McKee et al. (1993): k-month sums; per calendar month a gamma fit to the non-zero sums,
    H = q + (1 - q) G(x) with q the share of zeros, then the standard normal quantile."""
    x = np.array([np.nan if v is None else v for v in monthly], dtype=float)
    agg = np.full(len(x), np.nan)
    for i in range(scale - 1, len(x)):
        agg[i] = x[i - scale + 1 : i + 1].sum()
    out: list[float | None] = [None] * len(x)
    for m in range(1, 13):
        idx = [i for i in range(len(x)) if months[i] == m and np.isfinite(agg[i])]
        vals = agg[idx]
        if len(vals) < 10:
            continue
        zero = float(np.mean(vals == 0))
        pos = vals[vals > 0]
        a, _, sc = stats.gamma.fit(pos, floc=0)
        for i in idx:
            h = zero + (1 - zero) * stats.gamma.cdf(agg[i], a, scale=sc)
            out[i] = float(stats.norm.ppf(min(max(h, 1e-6), 1 - 1e-6)))
    return out


SPI_CLASS = [(2.0, "extremely wet"), (1.5, "very wet"), (1.0, "moderately wet"), (-1.0, "near normal"), (-1.5, "moderately dry"), (-2.0, "severely dry"), (-math.inf, "extremely dry")]


@register("algo.spi")
def run_spi(inputs: list[dict], params: dict) -> dict:
    d = inputs[0]
    if "variables" in d:
        k = params.get("variable") or next((v for v in d["variables"] if "precip" in v), next(iter(d["variables"])))
        times, values = d["times"], d["variables"][k]["values"]
    else:
        times, values = d["times"], d["values"]
    if d.get("cadence") != "1mo":
        times, values = monthly_sums(times, values)
    scale = int(params.get("scale_months", 3))
    s = spi(values, [int(t[5:7]) for t in times], scale)
    latest = next(((t, v) for t, v in zip(reversed(times), reversed(s), strict=True) if v is not None), (None, None))
    cls = next(name for lim, name in SPI_CLASS if latest[1] is not None and latest[1] >= lim) if latest[1] is not None else None
    return {"kind": "index_series", "times": times, "values": s, "unit": "1", "measurand": "spi", "quantities": {"latest_spi": q(latest[1], "1", at=latest[0]), "class": q(cls or "unknown", "1"), "scale": q(scale, "month")}}

