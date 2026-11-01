"""WP-11b, G-4 rows 85 to 92: lunar distance, absolute magnitude, physical size, wave climate,
WBGT estimate, precipitation statistics and warming stripes."""

import math

import numpy as np
import pytest

from icurus.algorithms.extra import (
    absolute_magnitude,
    longest_dry_spell,
    physical_size_kpc,
    run_absolute_magnitude,
    run_angular_to_physical,
    run_precip_stats,
    run_selenographic_distance,
    run_stripes,
    run_wave_stats,
    run_wbgt_estimate,
    wbgt_estimate,
)
from tests.algorithms.conftest import hourly, monthly


def test_lunar_distance():
    # a quarter of the circumference from the pole to the equator
    out = run_selenographic_distance([], {"target": {"coordinates": {"latitude": -90, "longitude": 0}}, "to": {"latitude": 0, "longitude": 45}})
    assert out["quantities"]["distance"]["value"] == pytest.approx(math.pi / 2 * 1737.4)
    with pytest.raises(ValueError):
        run_selenographic_distance([], {"target": {"coordinates": {}}})


def test_absolute_magnitude_and_size():
    assert absolute_magnitude(4.83, 10) == pytest.approx(4.83)  # the Sun's absolute V magnitude at 10 pc
    assert absolute_magnitude(-1.46, 2.64) == pytest.approx(1.43, abs=0.01)  # Sirius
    out = run_absolute_magnitude([{"sources": [{"phot_g_mean_mag": 9.5}]}, {"quantities": {"distance": {"value": 1.8282, "uncertainty": {"low": 1.828, "high": 1.8284}}}}], {})
    a = out["quantities"]["absolute_magnitude"]
    assert a["value"] == pytest.approx(9.5 - 5 * math.log10(0.18282)) and a["uncertainty"]["low"] < a["value"] < a["uncertainty"]["high"]
    assert physical_size_kpc(206.265, 1) == pytest.approx(1.0, rel=1e-6)  # 206 arcsec at 1 Mpc is 1 kpc
    z = run_angular_to_physical([], {"angular_size_arcsec": 360, "redshift": 0.0035})
    assert z["quantities"]["physical_size"]["value"] == pytest.approx(physical_size_kpc(360, 299792.458 * 0.0035 / 70)) and "H0 = 70" in z["notes"][0]


def test_wave_stats(timed):
    n = 24 * 365
    h = list(np.random.default_rng(0).gamma(4, 0.4, n))
    out = timed(run_wave_stats, [{"times": hourly(n), "variables": {"wave_height": {"values": h, "unit": "m"}}}], {"threshold_m": 3})
    qs = out["quantities"]
    assert qs["hs_p50"]["value"] < qs["hs_p90"]["value"] < qs["hs_p99"]["value"] <= qs["hs_max"]["value"] and 0 < qs["days_above_threshold"]["value"] <= 366


def test_wbgt_estimate_is_labelled():
    assert wbgt_estimate(30, 50) == pytest.approx(0.567 * 30 + 0.393 * (0.5 * 6.105 * math.exp(17.27 * 30 / 267.7)) + 3.94)
    out = run_wbgt_estimate([{"times": hourly(2), "variables": {"temperature_2m": {"values": [35.0, None], "unit": "degC"}, "relative_humidity_2m": {"values": [60.0, 50.0], "unit": "percent"}}}], {})
    assert out["variables"]["wbgt_estimate"]["values"][1] is None and "estimated" in out["notes"][0]


def test_precip_stats(timed):
    vals = [0.0, 0.2, 5.0, 12.0, None, 0.0, 0.0, 0.0, 30.0]
    assert longest_dry_spell(vals, 1.0) == 3
    out = run_precip_stats([{"times": hourly(len(vals)), "variables": {"precipitation_sum": {"values": vals, "unit": "mm"}}}], {})
    assert out["quantities"]["total"]["value"] == pytest.approx(47.2) and out["quantities"]["wet_days"]["value"] == 3 and out["quantities"]["max_daily"]["value"] == 30
    n = 365 * 50
    timed(run_precip_stats, [{"times": hourly(n), "variables": {"precipitation_sum": {"values": list(np.random.default_rng(1).gamma(0.5, 6, n)), "unit": "mm"}}}], {})


def test_stripes_pair_anomalies_with_the_trend():
    years = list(range(1950, 2026))
    t = monthly(1950, [0.0] * 12 * len(years))
    v = [0.02 * (int(x[:4]) - 1950) + 14 for x in t]
    out = run_stripes([{"times": t, "values": v, "unit": "degC", "measurand": "temperature"}], {})
    assert out["unit"] == "delta_degC" and len(out["periods"]) == len(years)
    assert out["quantities"]["trend"]["value"] == pytest.approx(0.2) and out["quantities"]["warmest_year"]["value"] == 2025
    base = [p["value"] for p in out["periods"] if 1991 <= int(p["label"]) <= 2020]
    assert sum(base) / len(base) == pytest.approx(0, abs=1e-9)
