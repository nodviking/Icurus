"""Trend with significance (spec p. 43 eq. 2): Mann-Kendall with tie correction, the pre-whitened
variant for autocorrelated series, and Sen's slope with its confidence interval."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import numpy as np
from scipy import stats

from icurus.algorithms import q, register


@dataclass
class MannKendall:
    s: int
    var_s: float
    z: float
    p: float
    n: int
    prewhitened: bool
    lag1: float


def _s_var(x: np.ndarray) -> tuple[int, float]:
    n = len(x)
    s = 0
    for k in range(n - 1):
        s += int(np.sign(x[k + 1 :] - x[k]).sum())
    _, counts = np.unique(x, return_counts=True)
    ties = counts[counts > 1]
    var = (n * (n - 1) * (2 * n + 5) - float((ties * (ties - 1) * (2 * ties + 5)).sum())) / 18
    return s, var


def lag1(x: np.ndarray) -> float:
    if len(x) < 3:
        return 0.0
    d = x - x.mean()
    den = float((d * d).sum())
    return float((d[1:] * d[:-1]).sum() / den) if den else 0.0


def mann_kendall(values, prewhiten: bool | None = None) -> MannKendall:
    """`prewhiten=None` pre-whitens when the lag-1 autocorrelation is significant at 5%."""
    x = np.asarray([v for v in values if v is not None and np.isfinite(v)], dtype=float)
    n = len(x)
    if n < 3:
        raise ValueError("a trend test needs at least 3 values")
    r1 = lag1(x)
    significant = abs(r1) > 1.96 / np.sqrt(n)
    pw = significant if prewhiten is None else prewhiten
    y = x[1:] - r1 * x[:-1] if pw else x
    s, var = _s_var(y)
    z = (s - 1) / np.sqrt(var) if s > 0 else (s + 1) / np.sqrt(var) if s < 0 else 0.0
    p = 2 * (1 - stats.norm.cdf(abs(z)))
    return MannKendall(s, var, float(z), float(p), len(y), bool(pw), r1)


def sen_slope(values, alpha: float = 0.05) -> tuple[float, float, float]:
    """Median of pairwise slopes per step, with the (1 - alpha) interval from Var(S)."""
    x = np.asarray(values, dtype=float)
    idx = np.arange(len(x))
    ok = np.isfinite(x)
    x, idx = x[ok], idx[ok]
    i, j = np.triu_indices(len(x), k=1)
    slopes = np.sort((x[j] - x[i]) / (idx[j] - idx[i]))
    med = float(np.median(slopes))
    _, var = _s_var(x)
    c = stats.norm.ppf(1 - alpha / 2) * np.sqrt(var)
    nn = len(slopes)
    m1, m2 = int(np.floor((nn - c) / 2)), int(np.ceil((nn + c) / 2))
    lo = float(slopes[max(0, min(nn - 1, m1 - 1))])
    hi = float(slopes[max(0, min(nn - 1, m2))])
    return med, lo, hi


def years_per_step(times: list[str]) -> float:
    if len(times) < 2:
        return 1.0
    t = [datetime.fromisoformat(s) for s in times]
    return ((t[-1] - t[0]).total_seconds() / (len(t) - 1)) / (365.25 * 86400)


def _series(inputs: list[dict]) -> tuple[list[str], list[float], str, str]:
    d = inputs[0]
    if "values" in d:
        return d["times"], d["values"], d.get("unit", "1"), d.get("measurand", "value")
    var = next(iter(d["variables"]))
    return d["times"], d["variables"][var]["values"], d["variables"][var]["unit"], var


@register("algo.mann_kendall")
def run_mann_kendall(inputs: list[dict], params: dict) -> dict:
    _, values, unit, measurand = _series(inputs)
    mk = mann_kendall(values, params.get("prewhiten"))
    direction = "increasing" if mk.s > 0 else "decreasing" if mk.s < 0 else "none"
    return {"kind": "trend_estimate", "measurand": measurand, "quantities": {"mk_s": q(mk.s, "1"), "mk_z": q(round(mk.z, 6), "1"), "p_value": q(mk.p, "1"), "n": q(mk.n, "count"), "lag1_autocorrelation": q(round(mk.lag1, 6), "1")}, "direction": direction, "prewhitened": mk.prewhitened, "input_unit": unit}


@register("algo.sen_slope")
def run_sen_slope(inputs: list[dict], params: dict) -> dict:
    times, values, unit, measurand = _series(inputs)
    med, lo, hi = sen_slope(values, params.get("alpha", 0.05))
    per = params.get("per", "decade")
    scale = {"year": 1, "decade": 10}[per] / years_per_step(times)
    mk = mann_kendall(values, params.get("prewhiten"))
    return {"kind": "trend_estimate", "measurand": measurand, "quantities": {"slope": q(med * scale, f"{unit}/{per}", lo * scale, hi * scale), "p_value": q(mk.p, "1"), "n": q(mk.n, "count")}, "per": per, "input_unit": unit}
