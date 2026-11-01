"""WP-11b: marine heatwaves (Hobday et al. 2016), the sea level trend and the SPI (p. 45)."""

from datetime import date, timedelta

import numpy as np
import pytest

from icurus.algorithms.ocean import (
    climatology,
    harmonic_trend,
    marine_heatwaves,
    run_marine_heatwave,
    run_sea_level_trend,
    run_spi,
    spi,
)
from tests.algorithms.conftest import monthly


def daily(start: date, n: int):
    return [start + timedelta(days=i) for i in range(n)]


def sst(days, rng, events=()):
    v = [28 + 1.5 * np.sin(2 * np.pi * (d.timetuple().tm_yday) / 365.25) + rng.normal(0, 0.3) for d in days]
    for a, b, add in events:
        for i in range(a, b):
            v[i] += add
    return v


def test_a_known_heatwave_is_found_and_categorised(timed):
    rng = np.random.default_rng(0)
    ds = daily(date(1991, 1, 1), 30 * 365 + 7 + 400)
    v = sst(ds, rng, [(len(ds) - 100, len(ds) - 90, 2.5), (len(ds) - 50, len(ds) - 47, 2.5)])
    clim, thr = timed(climatology, ds, v, (1991, 2020), limit_s=10)
    ev = marine_heatwaves(ds, v, clim, thr)
    late = [e for e in ev if e["start"] >= ds[-120].isoformat()]
    assert len(late) == 1 and late[0]["duration_days"] >= 10 and late[0]["category"] in ("III", "IV")  # 3 days is too short
    # gaps of up to two days join two events
    v2 = list(v)
    v2[len(ds) - 95] -= 3
    assert len([e for e in marine_heatwaves(ds, v2, clim, thr) if e["start"] >= ds[-120].isoformat()]) == 1


def test_marine_heatwave_on_a_grid_with_a_baseline():
    rng = np.random.default_rng(1)
    base_days = daily(date(1991, 1, 1), 365 * 30 + 7)
    recent = daily(date(2026, 9, 1), 60)
    def grid(ds, v):
        return {"times": [d.isoformat() + "T00:00:00Z" for d in ds], "lats": [12.5, 13.0], "lons": [80.0, 80.5], "values": [[[x, x], [x, None]] for x in v], "unit": "degC"}
    rv = sst(recent, rng, [(30, 45, 3.0)])
    out = run_marine_heatwave([grid(recent, rv), grid(base_days, sst(base_days, rng))], {})
    assert out["quantities"]["event_count"]["value"] == 1 and out["events"][0]["duration_days"] >= 15 and out["quantities"]["max_intensity"]["unit"] == "delta_degC"


def test_sea_level_trend_removes_the_seasons(timed):
    rng = np.random.default_rng(2)
    t = np.arange(0, 25, 1 / 365.25)
    y = 3.3 * t + 40 * np.sin(2 * np.pi * t) + 10 * np.cos(4 * np.pi * t) + rng.normal(0, 5, len(t))
    slope, se, _ = timed(harmonic_trend, t, y)
    assert slope == pytest.approx(3.3, abs=3 * se) and se < 0.2
    times = [(date(2000, 1, 1) + timedelta(days=i)).isoformat() + "T00:00:00Z" for i in range(len(t))]
    out = run_sea_level_trend([{"times": times, "variables": {"sla": {"values": list(y / 1000), "unit": "m"}}}], {})
    assert out["quantities"]["slope"]["unit"] == "mm/yr" and out["quantities"]["slope"]["value"] == pytest.approx(3.3, abs=0.3)


def test_spi_is_standard_normal_and_flags_drought(timed):
    rng = np.random.default_rng(3)
    n = 50 * 12
    rain = list(rng.gamma(2.0, 30.0, n))
    rain[-3:] = [0.0, 0.0, 1.0]
    s = timed(spi, rain, [i % 12 + 1 for i in range(n)], 3)
    vals = np.array([x for x in s if x is not None])
    assert abs(vals.mean()) < 0.15 and 0.8 < vals.std() < 1.2 and s[-1] < -2
    out = run_spi([{"times": monthly(1976, rain), "values": rain, "unit": "mm", "measurand": "precipitation", "cadence": "1mo"}], {"scale_months": 3})
    assert out["quantities"]["class"]["value"] == "extremely dry"
