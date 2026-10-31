"""Planetary science and astronomy (spec p. 44): the crater size-frequency distribution, distance
from parallax and the box least squares transit search."""

from __future__ import annotations

import math
from itertools import pairwise

import numpy as np

from icurus.algorithms import q, register

# ---------- crater size-frequency distribution ----------


def crater_sfd(diameters: list[float], area_km2: float, n_boot: int = 200, seed: int = 0) -> dict:
    """Cumulative N(>=D) per km2 in sqrt(2) bins, the R-plot value R = D^3 dN / (A dD) at the
    geometric bin centre, and the cumulative slope with a bootstrap interval (Crater Analysis
    Techniques Working Group 1979)."""
    d = np.sort(np.asarray(diameters, dtype=float))
    if len(d) < 5:
        raise ValueError("too few craters for a size-frequency distribution")
    edges = d.min() * np.sqrt(2) ** np.arange(0, int(np.ceil(np.log(d.max() / d.min()) / np.log(np.sqrt(2)))) + 2)
    rows = []
    for lo, hi in pairwise(edges):
        n_bin = int(((d >= lo) & (d < hi)).sum())
        n_cum = int((d >= lo).sum())
        centre = math.sqrt(lo * hi)
        rows.append({"d_min_km": float(lo), "d_max_km": float(hi), "n": n_bin, "n_cum": n_cum, "cumulative_density": n_cum / area_km2, "r_value": centre**3 * n_bin / (area_km2 * (hi - lo)) if n_bin else None})

    def slope(sample):
        xs, ys = [], []
        for lo in edges[:-1]:
            c = (sample >= lo).sum()
            if c > 0:
                xs.append(math.log10(lo))
                ys.append(math.log10(c / area_km2))
        return float(np.polyfit(xs, ys, 1)[0]) if len(xs) >= 3 else float("nan")

    s = slope(d)
    rng = np.random.default_rng(seed)
    boots = [slope(rng.choice(d, len(d))) for _ in range(n_boot)]
    lo, hi = np.nanpercentile(boots, [2.5, 97.5])
    return {"bins": rows, "slope": s, "slope_low": float(lo), "slope_high": float(hi)}


@register("algo.crater_sfd")
def run_crater_sfd(inputs: list[dict], params: dict) -> dict:
    o = inputs[0]
    min_d = float(params.get("min_diameter_km", 1))
    ds = [c["diameter_km"] for c in o["objects"] if c.get("diameter_km") and c["diameter_km"] >= min_d]
    area = float(o["area_km2"])
    r = crater_sfd(ds, area)
    n1 = sum(1 for x in ds if x >= 1) / area
    return {
        "kind": "distribution",
        "quantities": {"crater_count": q(len(ds), "count"), "density_ge_1km": q(n1, "1/km^2"), "cumulative_slope": q(r["slope"], "1", r["slope_low"], r["slope_high"]), "area": q(area, "km^2")},
        "bins": [[b["d_min_km"], b["cumulative_density"]] for b in r["bins"]],
        "bin_columns": ["diameter_km", "cumulative_density_per_km2"],
        "r_plot": [[math.sqrt(b["d_min_km"] * b["d_max_km"]), b["r_value"]] for b in r["bins"] if b["r_value"]],
        "fit": {"slope": r["slope"]},
    }


# ---------- distance from parallax ----------


def parallax_distance(parallax_mas: float, error_mas: float, min_snr: float = 5) -> tuple[float, float, float] | None:
    """d = 1000 / parallax when parallax / error > 5; the interval inverts parallax +/- error."""
    if parallax_mas <= 0 or error_mas <= 0 or parallax_mas / error_mas <= min_snr:
        return None
    return 1000 / parallax_mas, 1000 / (parallax_mas + error_mas), 1000 / (parallax_mas - error_mas)


@register("algo.parallax_distance")
def run_parallax_distance(inputs: list[dict], params: dict) -> dict:
    src = inputs[0]["sources"][0] if inputs[0].get("sources") else inputs[0]
    plx, err = src.get("parallax"), src.get("parallax_error")
    out = parallax_distance(float(plx or 0), float(err or 0)) if plx is not None and err is not None else None
    snr = (plx / err) if plx and err else None
    if out is None:
        # the catalogue's probabilistic distance is not loaded; say so instead of inverting a noisy parallax
        return {"kind": "scalar_with_uncertainty", "quantities": {"distance": q(None, "pc"), "parallax_snr": q(snr, "1")}, "warnings": ["The parallax is too uncertain (signal to noise 5 or less) to invert into a distance."]}
    d, lo, hi = out
    return {"kind": "scalar_with_uncertainty", "quantities": {"distance": q(d, "pc", lo, hi, interval="parallax_1sigma"), "distance_ly": q(d * 3.26156, "ly", lo * 3.26156, hi * 3.26156, interval="parallax_1sigma"), "parallax_snr": q(snr, "1")}, "source_id": str(src.get("source_id", ""))}


# ---------- box least squares ----------

R_SUN_IN_R_EARTH = 109.076


def bls(t: np.ndarray, f: np.ndarray, periods: np.ndarray, durations: np.ndarray, n_phase: int = 200) -> dict:
    """Kovacs, Zucker and Mazeh (2002): for each period and duration, the box that maximises the
    signal residue; the depth is the mean out-of-transit flux minus the mean in-transit flux."""
    f = f / np.median(f)
    best = {"power": -1.0}
    for p in periods:
        ph = (t % p) / p
        order = np.argsort(ph)
        ph_s, f_s = ph[order], f[order]
        for dur in durations:
            q_ = dur / p
            if q_ >= 0.5:
                continue
            for start in np.linspace(0, 1, n_phase, endpoint=False):
                inside = ((ph_s - start) % 1) < q_
                n_in = inside.sum()
                if n_in < 3 or n_in == len(f_s):
                    continue
                r = n_in / len(f_s)
                s = (f_s[inside] - 1).sum() / len(f_s)
                power = s * s / (r * (1 - r))
                if power > best["power"]:
                    depth = float(f_s[~inside].mean() - f_s[inside].mean())
                    best = {"power": float(power), "period": float(p), "duration": float(dur), "t0": float(start * p + dur / 2), "depth": depth, "n_in": int(n_in)}
    noise = float(np.std(f))
    best["snr"] = best["depth"] / noise * math.sqrt(best["n_in"]) if noise > 0 else None
    return best


@register("algo.bls")
def run_bls(inputs: list[dict], params: dict) -> dict:
    d = inputs[0]
    t = np.asarray(d["times"], dtype=float)
    f = np.asarray(d["flux"], dtype=float)
    ok = np.isfinite(t) & np.isfinite(f)
    t, f = t[ok], f[ok]
    span = t.max() - t.min()
    periods = np.exp(np.linspace(np.log(float(params.get("min_period_d", 0.5))), np.log(float(params.get("max_period_d", span / 2))), int(params.get("n_periods", 400))))
    durations = np.array(params.get("durations_d", [0.04, 0.08, 0.12, 0.2]))
    b = bls(t, f, periods, durations)
    rstar = params.get("stellar_radius_rsun")
    qs = {"orbital_period": q(b["period"], "day"), "transit_depth": q(b["depth"] * 1e6, "ppm"), "transit_duration": q(b["duration"] * 24, "h"), "snr": q(b["snr"], "1")}
    if rstar and b["depth"] > 0:
        qs["planet_radius"] = q(float(rstar) * math.sqrt(b["depth"]) * R_SUN_IN_R_EARTH, "earth_radius")
    events = [{"time": float(b["t0"] + k * b["period"]), "depth": b["depth"]} for k in range(int(span // b["period"]) + 1)]
    return {"kind": "event_list", "events": events, "quantities": qs, "warnings": [] if (b["snr"] or 0) >= 7 else ["The transit signal is weak (signal to noise below 7); treat it as a candidate."]}
