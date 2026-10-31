"""Anomaly against a baseline (spec p. 43): a_t = x_t - mean_m, z_t = a_t / s_m, where m is the
same calendar month (or day of year) over the baseline, default 1991 to 2020."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime

import numpy as np

from icurus.algorithms import q, register


def climatology(times: list[str], values: list[float | None], baseline: tuple[int, int] = (1991, 2020), by: str = "month") -> dict[int, tuple[float, float, int]]:
    groups: dict[int, list[float]] = defaultdict(list)
    for t, v in zip(times, values, strict=True):
        d = datetime.fromisoformat(t)
        if v is None or not baseline[0] <= d.year <= baseline[1]:
            continue
        groups[d.month if by == "month" else d.timetuple().tm_yday].append(float(v))
    return {k: (float(np.mean(v)), float(np.std(v, ddof=1)) if len(v) > 1 else float("nan"), len(v)) for k, v in groups.items()}


def anomalies(times, values, clim, by: str = "month") -> list[tuple[str, float, float | None]]:
    out = []
    for t, v in zip(times, values, strict=True):
        if v is None:
            continue
        d = datetime.fromisoformat(t)
        key = d.month if by == "month" else d.timetuple().tm_yday
        if key not in clim:
            continue
        mean, sd, _ = clim[key]
        a = float(v) - mean
        out.append((t, a, a / sd if sd and np.isfinite(sd) else None))
    return out


@register("algo.anomaly")
def run_anomaly(inputs: list[dict], params: dict) -> dict:
    """inputs[0]: the series; inputs[1] (optional): a longer series holding the baseline years."""
    d = inputs[0]
    base_src = inputs[1] if len(inputs) > 1 else d
    var = params.get("variable")

    def tv(x):
        if "values" in x:
            return x["times"], x["values"], x.get("unit", "1")
        k = var or next(iter(x["variables"]))
        return x["times"], x["variables"][k]["values"], x["variables"][k]["unit"]

    times, values, unit = tv(d)
    bt, bv, _ = tv(base_src)
    baseline = tuple(params.get("baseline", (1991, 2020)))
    by = params.get("by", "month")
    clim = climatology(bt, bv, baseline, by)
    if not clim:
        raise ValueError(f"no values inside the baseline {baseline[0]} to {baseline[1]}")
    rows = anomalies(times, values, clim, by)
    if not rows:
        raise ValueError("no values to compare with the baseline")
    last = rows[-1]
    a_unit = f"delta_{unit}" if not unit.startswith("delta_") else unit
    mean_a = float(np.mean([r[1] for r in rows]))
    zs = [r[2] for r in rows if r[2] is not None]
    years = {k: n for k, (_, _, n) in clim.items()}
    return {
        "kind": "anomaly",
        "quantities": {"anomaly": q(last[1], a_unit, at=last[0]), "z_score": q(last[2], "1", at=last[0]), "mean_anomaly": q(mean_a, a_unit), "mean_z_score": q(float(np.mean(zs)) if zs else None, "1")},
        "series": {"times": [r[0] for r in rows], "anomaly": [r[1] for r in rows], "z": [r[2] for r in rows], "unit": a_unit},
        "baseline": {"start": baseline[0], "end": baseline[1], "by": by, "min_years": min(years.values())},
    }
