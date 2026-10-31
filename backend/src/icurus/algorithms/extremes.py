"""Extremes, periodicity and relations between series (spec p. 43): GEV return levels, Lomb-Scargle,
STL, lagged correlation and zonal statistics."""

from __future__ import annotations

import math

import numpy as np
from scipy import signal, stats

from icurus.algorithms import q, register
from icurus.algorithms.trend import _series, lag1

# ---------- GEV return level ----------


def annual_maxima(times: list[str], values: list[float | None]) -> dict[int, float]:
    by: dict[int, float] = {}
    for t, v in zip(times, values, strict=True):
        if v is not None:
            y = int(t[:4])
            by[y] = max(by.get(y, -math.inf), v)
    return by


def gev_return_level(maxima: list[float], period_years: float, n_boot: int = 200, seed: int = 0) -> tuple[float, float, float, tuple[float, float, float]]:
    """Maximum likelihood GEV fit; the T-year level with a parametric bootstrap 95% interval."""
    x = np.asarray(maxima, dtype=float)
    if len(x) < 10:
        raise ValueError("a GEV fit needs at least 10 annual maxima")
    c, loc, scale = stats.genextreme.fit(x)
    p = 1 - 1 / period_years
    level = float(stats.genextreme.ppf(p, c, loc, scale))
    rng = np.random.default_rng(seed)
    boot = []
    for _ in range(n_boot):
        s = stats.genextreme.rvs(c, loc, scale, size=len(x), random_state=rng)
        bc, bl, bs = stats.genextreme.fit(s, c, loc=loc, scale=scale)
        boot.append(stats.genextreme.ppf(p, bc, bl, bs))
    lo, hi = np.percentile(boot, [2.5, 97.5])
    return level, float(lo), float(hi), (float(-c), float(loc), float(scale))  # xi = -c in scipy's sign


@register("algo.gev_return_level")
def run_gev(inputs: list[dict], params: dict) -> dict:
    times, values, unit, measurand = _series(inputs)
    am = annual_maxima(times, values)
    T = float(params.get("return_period_years", 100))
    level, lo, hi, (xi, mu, sigma) = gev_return_level(list(am.values()), T)
    return {
        "kind": "scalar_with_uncertainty",
        "measurand": measurand,
        "quantities": {"return_level": q(level, unit, lo, hi), "return_period": q(T, "yr"), "gev_shape": q(xi, "1"), "gev_location": q(mu, unit), "gev_scale": q(sigma, unit), "n_years": q(len(am), "count")},
        "annual_maxima": [[y, v] for y, v in sorted(am.items())],
    }


# ---------- Lomb-Scargle ----------


def _seconds(times: list[str]) -> np.ndarray:
    return np.array([np.datetime64(t.replace("Z", "")).astype("datetime64[s]").astype(float) for t in times])


def lomb_scargle(t: np.ndarray, y: np.ndarray, min_period: float, max_period: float, n: int = 2000) -> tuple[np.ndarray, np.ndarray]:
    """Normalised Lomb-Scargle power over periods spaced evenly in frequency."""
    freqs = np.linspace(1 / max_period, 1 / min_period, n)
    power = signal.lombscargle(t, y - y.mean(), 2 * np.pi * freqs, normalize=True)
    return 1 / freqs, power


@register("algo.lomb_scargle")
def run_lomb_scargle(inputs: list[dict], params: dict) -> dict:
    d = inputs[0]
    if "flux" in d:  # a light curve, times in days
        t, y, unit = np.asarray(d["times"], dtype=float), np.asarray(d["flux"], dtype=float), "day"
    else:
        times, values, _, _ = _series(inputs)
        keep = [(a, b) for a, b in zip(times, values, strict=True) if b is not None]
        t, y, unit = _seconds([a for a, _ in keep]) / 86400, np.array([b for _, b in keep], dtype=float), "day"
    span = t.max() - t.min()
    dt = np.median(np.diff(np.sort(t)))
    periods, power = lomb_scargle(t, y, float(params.get("min_period_d", 2 * dt)), float(params.get("max_period_d", span / 2)), int(params.get("n_freq", 2000)))
    i = int(np.argmax(power))
    m = len(periods)
    fap = 1 - (1 - (1 - power[i]) ** ((len(t) - 3) / 2)) ** m  # Horne and Baliunas (1986)
    step = max(1, m // 400)
    return {"kind": "spectrum", "quantities": {"best_period": q(float(periods[i]), unit), "peak_power": q(float(power[i]), "1"), "false_alarm_probability": q(float(min(1.0, max(0.0, fap))), "1"), "n": q(len(t), "count")}, "bins": [[float(p), float(w)] for p, w in zip(periods[::step], power[::step], strict=True)], "bin_columns": ["period_d", "power"]}


# ---------- STL ----------


def _loess(y: np.ndarray, span: int, w: np.ndarray | None = None, degree: int = 1) -> np.ndarray:
    """Local linear regression with tricube weights over `span` neighbours (Cleveland 1979)."""
    n = len(y)
    x = np.arange(n, dtype=float)
    w = np.ones(n) if w is None else w
    span = max(3, min(span, n))
    out = np.empty(n)
    for i in range(n):
        lo = min(max(0, i - span // 2), n - span)
        xs, ys, ws = x[lo : lo + span], y[lo : lo + span], w[lo : lo + span]
        h = max(abs(i - xs[0]), abs(xs[-1] - i)) + 1e-9
        k = ws * (1 - np.clip(np.abs(xs - i) / h, 0, 1) ** 3) ** 3
        if degree == 0 or k.sum() == 0:
            out[i] = np.average(ys, weights=k + 1e-12)
            continue
        X = np.vstack([np.ones_like(xs), xs - i]).T
        W = np.diag(k)
        beta = np.linalg.lstsq(X.T @ W @ X + 1e-9 * np.eye(2), X.T @ W @ ys, rcond=None)[0]
        out[i] = beta[0]
    return out


def stl(y: np.ndarray, period: int, n_inner: int = 2, n_outer: int = 1) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """STL (Cleveland et al. 1990): seasonal by LOESS of cycle subseries, low-pass, trend by LOESS;
    robustness weights from bisquare residuals in the outer loop."""
    n = len(y)
    if n < 2 * period:
        raise ValueError("STL needs at least two full periods")
    ns = 7
    nl = period + (1 - period % 2)  # next odd >= period
    nt = math.ceil(1.5 * period / (1 - 1.5 / ns))
    nt += 1 - nt % 2
    trend = np.zeros(n)
    rw = np.ones(n)
    for outer in range(n_outer + 1):
        for _ in range(n_inner):
            detr = y - trend
            cyc = np.empty(n)
            for k in range(period):
                idx = np.arange(k, n, period)
                cyc[idx] = _loess(detr[idx], ns, rw[idx])
            low = np.convolve(np.convolve(np.convolve(cyc, np.ones(period) / period, "same"), np.ones(period) / period, "same"), np.ones(3) / 3, "same")
            low = _loess(low, nl)
            seasonal = cyc - low
            trend = _loess(y - seasonal, nt, rw)
        if outer < n_outer:
            r = np.abs(y - seasonal - trend)
            h = 6 * np.median(r) + 1e-12
            rw = (1 - np.clip(r / h, 0, 1) ** 2) ** 2
    return trend, seasonal, y - trend - seasonal


@register("algo.stl")
def run_stl(inputs: list[dict], params: dict) -> dict:
    times, values, unit, measurand = _series(inputs)
    if any(v is None for v in values):
        raise ValueError("STL needs a regular series without gaps")
    period = int(params.get("period", 12))
    trend, seasonal, resid = stl(np.asarray(values, dtype=float), period, n_outer=int(params.get("robust_iterations", 1)))
    return {
        "kind": "components",
        "measurand": measurand,
        "times": times,
        "variables": {"trend": {"values": trend.tolist(), "unit": unit}, "seasonal": {"values": seasonal.tolist(), "unit": unit}, "remainder": {"values": resid.tolist(), "unit": unit}},
        "quantities": {"seasonal_amplitude": q(float(seasonal.max() - seasonal.min()), unit), "trend_change": q(float(trend[-1] - trend[0]), unit), "remainder_sd": q(float(resid.std()), unit), "period": q(period, "count")},
    }


# ---------- lagged correlation ----------


def effective_n(n: int, r1: float, r2: float) -> float:
    """Bretherton et al. (1999): N (1 - r1 r2) / (1 + r1 r2) for two AR(1) series."""
    return max(3.0, n * (1 - r1 * r2) / (1 + r1 * r2))


def lagged_correlation(a: np.ndarray, b: np.ndarray, max_lag: int) -> list[dict]:
    out = []
    for lag in range(-max_lag, max_lag + 1):
        x, y = (a[: len(a) - lag], b[lag:]) if lag >= 0 else (a[-lag:], b[: len(b) + lag])
        ok = ~(np.isnan(x) | np.isnan(y))
        x, y = x[ok], y[ok]
        if len(x) < 4:
            continue
        r = float(np.corrcoef(x, y)[0, 1])
        rho = float(stats.spearmanr(x, y).statistic)
        ne = effective_n(len(x), lag1(x), lag1(y))
        t = r * math.sqrt((ne - 2) / max(1e-12, 1 - r * r))
        out.append({"lag": lag, "pearson": r, "spearman": rho, "n": len(x), "n_effective": ne, "p_value": float(2 * stats.t.sf(abs(t), ne - 2))})
    return out


@register("algo.lagged_correlation")
def run_lagged_correlation(inputs: list[dict], params: dict) -> dict:
    ta, va, _, ma = _series(inputs[:1])
    tb, vb, _, mb = _series(inputs[1:2])
    common = sorted(set(ta) & set(tb))
    if len(common) < 6:
        raise ValueError("the two series share fewer than 6 time steps")
    ia, ib = dict(zip(ta, va, strict=True)), dict(zip(tb, vb, strict=True))
    a = np.array([np.nan if ia[t] is None else ia[t] for t in common], dtype=float)
    b = np.array([np.nan if ib[t] is None else ib[t] for t in common], dtype=float)
    rows = lagged_correlation(a, b, int(params.get("max_lag", 6)))
    best = max(rows, key=lambda r: abs(r["pearson"]))
    return {"kind": "scalar_with_uncertainty", "quantities": {"pearson_r": q(best["pearson"], "1"), "spearman_rho": q(best["spearman"], "1"), "best_lag": q(best["lag"], "step"), "p_value": q(best["p_value"], "1"), "n_effective": q(round(best["n_effective"], 1), "count")}, "lags": rows, "series": {"a": ma, "b": mb}, "bins": [[r["lag"], r["pearson"]] for r in rows], "bin_columns": ["lag", "pearson"]}


# ---------- zonal statistics ----------

KM_PER_DEG = 111.32


def cells_from(d: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray, float, float, str]:
    """(lat, lon, value) of every cell, the cell size in degrees and the unit, from a 2D or 3D grid."""
    if "points" in d:
        pts = [p for p in d["points"] if p.get("value") is not None]
        lats = np.array([p["lat"] for p in pts], dtype=float)
        lons = np.array([p["lon"] for p in pts], dtype=float)
        vals = np.array([p["value"] for p in pts], dtype=float)
        dlat = float(d.get("cell_deg") or (np.median(np.diff(np.unique(lats))) if len(np.unique(lats)) > 1 else 0.25))
        dlon = float(d.get("cell_deg") or (np.median(np.diff(np.unique(lons))) if len(np.unique(lons)) > 1 else 0.25))
        return lats, lons, vals, dlat, dlon, d["unit"]
    grid = np.array(d["values"], dtype=float)  # (T, lat, lon) or (T, depth, lat, lon)
    while grid.ndim > 2:
        grid = np.nanmean(grid, axis=0)
    la, lo = np.array(d["lats"], dtype=float), np.array(d["lons"], dtype=float)
    LA, LO = np.meshgrid(la, lo, indexing="ij")
    ok = np.isfinite(grid)
    return LA[ok], LO[ok], grid[ok], float(abs(np.median(np.diff(la)))) if len(la) > 1 else 0.25, float(abs(np.median(np.diff(lo)))) if len(lo) > 1 else 0.25, d["unit"]


def zonal_stats(lats, lons, vals, dlat, dlon, threshold: float | None = None) -> dict:
    """Area-weighted statistics: each cell weighs its true area (equal-area, cos latitude)."""
    area = (dlat * KM_PER_DEG) * (dlon * KM_PER_DEG * np.cos(np.radians(lats)))
    order = np.argsort(vals)
    cum = np.cumsum(area[order]) / area.sum()

    def pct(p):
        return float(vals[order][np.searchsorted(cum, p / 100)])

    out = {"mean": float(np.average(vals, weights=area)), "median": pct(50), "p10": pct(10), "p90": pct(90), "min": float(vals.min()), "max": float(vals.max()), "area_km2": float(area.sum()), "cells": len(vals)}
    if threshold is not None:
        out["area_above_km2"] = float(area[vals > threshold].sum())
    return out


@register("algo.zonal_stats")
def run_zonal_stats(inputs: list[dict], params: dict) -> dict:
    lats, lons, vals, dlat, dlon, unit = cells_from(inputs[0])
    if not len(vals):
        raise ValueError("no valid cells in the area")
    s = zonal_stats(lats, lons, vals, dlat, dlon, params.get("threshold"))
    qs = {k: q(s[k], unit) for k in ("mean", "median", "p10", "p90", "min", "max")} | {"area": q(s["area_km2"], "km^2"), "cells": q(s["cells"], "count")}
    if "area_above_km2" in s:
        qs["area_above_threshold"] = q(s["area_above_km2"], "km^2")
    return {"kind": "scalar_with_uncertainty", "quantities": qs, "threshold": params.get("threshold")}


