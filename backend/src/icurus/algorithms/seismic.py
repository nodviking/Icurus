"""Solid Earth (spec p. 44): b-value by Aki's maximum likelihood with Mc by maximum curvature plus
0.2, monthly rate trend with an aftershock flag, and seismic energy."""

from __future__ import annotations

import math
from collections import Counter
from datetime import datetime

import numpy as np

from icurus.algorithms import q, register
from icurus.algorithms.trend import mann_kendall, sen_slope


def mc_maxc(mags: list[float], dm: float = 0.1, correction: float = 0.2) -> float:
    """Completeness magnitude: the most frequent magnitude bin (maximum curvature) plus 0.2."""
    bins = Counter(round(math.floor(m / dm + 1e-9) * dm, 3) for m in mags)
    return round(max(bins.items(), key=lambda kv: (kv[1], -kv[0]))[0] + correction, 3)


def b_value(mags: list[float], mc: float, dm: float = 0.1) -> tuple[float, float, int]:
    """b = log10(e) / (mean M - (Mc - dM/2)); sigma = b / sqrt(N) (Aki 1965)."""
    m = np.asarray([x for x in mags if x >= mc - 1e-9], dtype=float)
    n = len(m)
    if n < 2:
        raise ValueError("too few events above the completeness magnitude")
    b = math.log10(math.e) / (m.mean() - (mc - dm / 2))
    return float(b), float(b / math.sqrt(n)), n


def energy_j(m: float) -> float:
    return 10 ** (1.5 * m + 4.8)


def _mags(cat: dict) -> list[float]:
    return [e["magnitude"] for e in cat["events"] if e.get("magnitude") is not None]


@register("algo.gr_bvalue")
def run_gr_bvalue(inputs: list[dict], params: dict) -> dict:
    mags = _mags(inputs[0])
    dm = float(params.get("dm", 0.1))
    mc = float(params["mc"]) if "mc" in params else mc_maxc(mags, dm)
    b, sigma, n = b_value(mags, mc, dm)
    warnings = ["Fewer than 50 events above completeness: the b-value is uncertain"] if n < 50 else []
    return {"kind": "scalar_with_uncertainty", "quantities": {"b_value": q(b, "1", b - 1.96 * sigma, b + 1.96 * sigma), "b_sigma": q(sigma, "1"), "mc": q(mc, "1"), "n": q(n, "count")}, "warnings": warnings, "method": "Aki maximum likelihood; Mc by maximum curvature plus 0.2; sigma = b / sqrt(N)"}


def monthly_counts(events: list[dict], mc: float, start: str, end: str) -> tuple[list[str], list[int]]:
    s, e = datetime.fromisoformat(start), datetime.fromisoformat(end)
    months, y, m = [], s.year, s.month
    while (y, m) < (e.year, e.month) or (y, m) == (e.year, e.month):
        months.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    c = Counter(ev["time"][:7] for ev in events if (ev.get("magnitude") or -9) >= mc - 1e-9)
    return [f"{k}-01T00:00:00Z" for k in months], [c.get(k, 0) for k in months]


@register("algo.event_rate_trend")
def run_event_rate_trend(inputs: list[dict], params: dict) -> dict:
    cat = inputs[0]
    ev = cat["events"]
    mags = _mags(cat)
    mc = float(params["mc"]) if "mc" in params else mc_maxc(mags)
    start = params.get("start") or (ev[0]["time"] if ev else None)
    end = params.get("end") or (ev[-1]["time"] if ev else None)
    if not start:
        raise ValueError("no events and no window")
    times, counts = monthly_counts(ev, mc, start, end)
    mk = mann_kendall(counts, params.get("prewhiten"))
    slope, lo, hi = sen_slope(counts)
    med = float(np.median(counts)) if counts else 0.0
    flags = []
    for big in (e for e in ev if (e.get("magnitude") or 0) >= mc + 2):
        k = big["time"][:7] + "-01T00:00:00Z"
        if k in times:
            i = times.index(k)
            if any(c > 3 * max(med, 1) for c in counts[i : i + 3]):
                flags.append({"mainshock": big["id"], "time": big["time"], "magnitude": big["magnitude"]})
    return {
        "kind": "trend_estimate",
        "quantities": {"rate_slope": q(slope * 12, "count/month per year", lo * 12, hi * 12), "p_value": q(mk.p, "1"), "mean_rate": q(float(np.mean(counts)), "count/month"), "months": q(len(counts), "count"), "mc": q(mc, "1")},
        "series": {"times": times, "counts": counts, "unit": "count/month"},
        "aftershock_sequences": flags,
    }


@register("algo.seismic_energy")
def run_seismic_energy(inputs: list[dict], params: dict) -> dict:
    mags = _mags(inputs[0])
    total = sum(energy_j(m) for m in mags)
    biggest = max(mags) if mags else None
    return {"kind": "scalar", "quantities": {"energy": q(total, "J"), "events": q(len(mags), "count"), "largest_magnitude": q(biggest, "1"), "largest_event_share": q(energy_j(biggest) / total if total else None, "1")}, "method": "log10 E = 1.5 M + 4.8 (J), summed"}


# ---------- STA/LTA (p. 44) ----------


def sta_lta(x: np.ndarray, n_sta: int, n_lta: int) -> np.ndarray:
    """Classic STA/LTA on the squared signal: mean over the last n_sta samples over the mean over
    the last n_lta samples; zero until the long window is full."""
    e = np.asarray(x, dtype=float) ** 2
    c = np.concatenate([[0.0], np.cumsum(e)])
    ratio = np.zeros(len(e))
    i = np.arange(n_lta, len(e) + 1)
    sta = (c[i] - c[i - n_sta]) / n_sta
    lta = (c[i] - c[i - n_lta]) / n_lta
    ratio[i - 1] = np.where(lta > 0, sta / np.maximum(lta, 1e-30), 0)
    return ratio


def triggers(ratio: np.ndarray, on: float, off: float) -> list[tuple[int, int]]:
    out, start = [], None
    for k, r in enumerate(ratio):
        if start is None and r > on:
            start = k
        elif start is not None and r < off:
            out.append((start, k))
            start = None
    if start is not None:
        out.append((start, len(ratio) - 1))
    return out


@register("algo.stalta")
def run_stalta(inputs: list[dict], params: dict) -> dict:
    from datetime import datetime, timedelta

    w = inputs[0]
    fs = float(w["sampling_rate"])
    comp = params.get("component", "Z")
    x = np.asarray(w["components"][comp], dtype=float)
    x = x - x.mean()
    ratio = sta_lta(x, max(1, int(float(params.get("sta_s", 1)) * fs)), max(2, int(float(params.get("lta_s", 30)) * fs)))
    t0 = datetime.fromisoformat(w["start"])
    ev = [{"start": (t0 + timedelta(seconds=a / fs)).isoformat(), "end": (t0 + timedelta(seconds=b / fs)).isoformat(), "peak_ratio": float(ratio[a : b + 1].max())} for a, b in triggers(ratio, float(params.get("on", 3.5)), float(params.get("off", 1.5)))]
    return {"kind": "event_list", "events": ev, "quantities": {"event_count": q(len(ev), "count"), "max_ratio": q(float(ratio.max()), "1")}, "station": w.get("station")}
