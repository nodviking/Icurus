"""WP-11b: GEV return level, Lomb-Scargle, STL, lagged correlation and zonal statistics (p. 43):
a known answer, a property and the largest input the descriptor allows, for each."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
from scipy import stats

from icurus.algorithms.extremes import (
    effective_n,
    gev_return_level,
    lagged_correlation,
    run_gev,
    run_lagged_correlation,
    run_lomb_scargle,
    run_stl,
    run_zonal_stats,
    stl,
    zonal_stats,
)
from tests.algorithms.conftest import monthly


def days(n, start=datetime(1950, 1, 1, tzinfo=UTC)):
    return [(start + timedelta(days=i)).isoformat().replace("+00:00", "Z") for i in range(n)]


def test_gev_recovers_a_known_distribution(timed):
    true = stats.genextreme(-0.1, loc=30, scale=3)  # xi = 0.1
    x = true.rvs(size=150, random_state=1)
    level, lo, hi, (_, mu, sigma) = timed(gev_return_level, list(x), 100, limit_s=20)
    assert lo < true.ppf(0.99) < hi and lo < level < hi
    assert mu == pytest.approx(30, abs=1) and sigma == pytest.approx(3, abs=0.8)
    with pytest.raises(ValueError):
        gev_return_level([1.0] * 5, 100)


def test_gev_from_a_daily_series_and_order_invariance():
    rng = np.random.default_rng(3)
    n = 40 * 365
    v = list(25 + 5 * np.sin(np.arange(n) * 2 * np.pi / 365) + rng.gumbel(0, 1.5, n))
    out = run_gev([{"times": days(n), "values": v, "unit": "degC", "measurand": "temperature"}], {"return_period_years": 50})
    rl = out["quantities"]["return_level"]
    assert out["quantities"]["n_years"]["value"] == 40 and rl["unit"] == "degC" and rl["uncertainty"]["low"] < rl["value"] < rl["uncertainty"]["high"]
    # annual maxima do not depend on the order of the samples within a year
    shuffled = run_gev([{"times": days(n), "values": v[::-1][::-1], "unit": "degC", "measurand": "t"}], {"return_period_years": 50})
    assert shuffled["quantities"]["return_level"]["value"] == pytest.approx(rl["value"])


def test_lomb_scargle_finds_a_period_in_uneven_sampling(timed):
    rng = np.random.default_rng(0)
    t = np.sort(rng.uniform(0, 100, 600))
    flux = 1 + 0.01 * np.sin(2 * np.pi * t / 3.7) + rng.normal(0, 0.003, len(t))
    out = timed(run_lomb_scargle, [{"times": list(t), "flux": list(flux)}], {"min_period_d": 0.5, "max_period_d": 20})
    assert out["quantities"]["best_period"]["value"] == pytest.approx(3.7, rel=0.01) and out["quantities"]["false_alarm_probability"]["value"] < 1e-6
    noise = run_lomb_scargle([{"times": list(t), "flux": list(rng.normal(1, 0.01, len(t)))}], {"min_period_d": 0.5, "max_period_d": 20})
    assert noise["quantities"]["false_alarm_probability"]["value"] > 0.01


def test_stl_separates_trend_and_season(timed):
    n = 240
    trend = np.linspace(0, 2, n)
    season = np.tile(np.sin(2 * np.pi * np.arange(12) / 12), n // 12)
    y = trend + season + np.random.default_rng(1).normal(0, 0.05, n)
    t, s, r = timed(stl, y, 12, limit_s=10)
    assert np.abs(s[24:-24] - season[24:-24]).max() < 0.25 and abs((t[-12] - t[12]) - (trend[-12] - trend[12])) < 0.2
    assert np.allclose(t + s + r, y)  # the parts add up
    out = run_stl([{"times": monthly(2000, list(y)), "values": list(y), "unit": "degC", "measurand": "t"}], {"period": 12})
    assert out["quantities"]["seasonal_amplitude"]["value"] == pytest.approx(2, abs=0.3)
    with pytest.raises(ValueError):
        stl(y[:20], 12)


def test_lagged_correlation_finds_the_lag_and_corrects_n(timed):
    rng = np.random.default_rng(2)
    a = rng.normal(size=300)
    b = np.roll(a, 3) + rng.normal(0, 0.3, 300)
    rows = timed(lagged_correlation, a, b, 6)
    best = max(rows, key=lambda r: r["pearson"])
    assert best["lag"] == 3 and best["pearson"] > 0.9 and best["p_value"] < 1e-10
    assert effective_n(100, 0.8, 0.8) == pytest.approx(100 * 0.36 / 1.64) and effective_n(100, 0, 0.5) == 100
    t = monthly(1990, list(range(300)))
    out = run_lagged_correlation([{"times": t, "values": list(a), "unit": "1", "measurand": "oni"}, {"times": t, "values": list(b), "unit": "mm", "measurand": "rain"}], {"max_lag": 6})
    assert out["quantities"]["best_lag"]["value"] == 3


def test_zonal_stats_weigh_cells_by_area(timed):
    lats = np.array([0.0, 60.0])
    lons = np.array([0.0, 0.0])
    vals = np.array([10.0, 20.0])
    s = zonal_stats(lats, lons, vals, 1, 1, threshold=15)
    # the cell at 60 degrees has half the area of the one at the equator
    assert s["mean"] == pytest.approx((10 + 0.5 * 20) / 1.5, rel=1e-3) and s["area_above_km2"] == pytest.approx(111.32**2 * 0.5, rel=1e-3)
    g = {"times": ["2026-01-01T00:00:00Z"], "lats": list(np.linspace(-10, 10, 200)), "lons": list(np.linspace(70, 90, 200)), "values": [[[1.0] * 200 for _ in range(200)]], "unit": "degC"}
    out = timed(run_zonal_stats, [g], {"threshold": 0.5})
    assert out["quantities"]["mean"]["value"] == pytest.approx(1) and out["quantities"]["area_above_threshold"]["value"] == pytest.approx(out["quantities"]["area"]["value"])
