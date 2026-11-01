"""WP-11b: crater size-frequency distribution, distance from parallax and box least squares (p. 44)."""

import math

import numpy as np
import pytest

from icurus.algorithms.space import bls, crater_sfd, parallax_distance, run_bls, run_crater_sfd, run_parallax_distance


def test_crater_sfd_recovers_a_power_law(timed):
    rng = np.random.default_rng(0)
    # cumulative N(>=D) ~ D^-2: diameters from a Pareto law with index 2 above 1 km
    d = (1 - rng.uniform(size=3000)) ** (-1 / 2)
    r = timed(crater_sfd, list(d), 5000.0, limit_s=10)
    assert r["slope_low"] < -2 < r["slope_high"] and r["bins"][0]["n_cum"] == 3000
    assert r["bins"][0]["cumulative_density"] == pytest.approx(3000 / 5000)
    out = run_crater_sfd([{"objects": [{"diameter_km": x} for x in d] + [{"diameter_km": 0.3}], "area_km2": 5000.0}], {})
    assert out["quantities"]["crater_count"]["value"] == 3000 and out["quantities"]["density_ge_1km"]["unit"] == "1/km^2"


def test_parallax_distance():
    d, lo, hi = parallax_distance(546.9759, 0.0401)  # Barnard's Star
    assert d == pytest.approx(1.8282, abs=1e-3) and lo < d < hi
    assert parallax_distance(1.0, 0.5) is None  # signal to noise 2
    out = run_parallax_distance([{"sources": [{"source_id": 1, "parallax": 0.5, "parallax_error": 0.3}]}], {})
    assert out["quantities"]["distance"]["value"] is None and out["warnings"]
    ok = run_parallax_distance([{"sources": [{"source_id": 1, "parallax": 100.0, "parallax_error": 1.0}]}], {})
    assert ok["quantities"]["distance"]["value"] == pytest.approx(10) and ok["quantities"]["distance_ly"]["value"] == pytest.approx(32.6156)


def test_bls_finds_an_injected_transit(timed):
    rng = np.random.default_rng(4)
    t = np.arange(0, 27, 2 / 1440)  # one TESS sector at 2 minute cadence
    f = 1 + rng.normal(0, 0.0005, len(t))
    period, dur, depth = 3.2, 0.1, 0.004
    f[((t - 0.7) % period) < dur] -= depth
    out = timed(run_bls, [{"times": list(t[::5]), "flux": list(f[::5])}], {"min_period_d": 1, "max_period_d": 10, "n_periods": 300, "stellar_radius_rsun": 1.0}, limit_s=60)
    assert out["quantities"]["orbital_period"]["value"] == pytest.approx(period, rel=0.01)
    assert out["quantities"]["transit_depth"]["value"] == pytest.approx(depth * 1e6, rel=0.25)
    assert out["quantities"]["planet_radius"]["value"] == pytest.approx(math.sqrt(depth) * 109.076, rel=0.15) and not out["warnings"]
    flat = bls(t[::20], 1 + rng.normal(0, 0.0005, len(t[::20])), np.linspace(1, 10, 50), np.array([0.1]))
    assert flat["snr"] < 7
