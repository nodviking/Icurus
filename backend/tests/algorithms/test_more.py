"""WP-11b: STA/LTA, solar wind dynamic pressure, the wind rose and the air quality category."""

import numpy as np
import pytest

from icurus.algorithms.atmos import aqi, run_aqi_category, run_wind_rose, wind_rose
from icurus.algorithms.seismic import run_stalta, sta_lta, triggers
from icurus.algorithms.solar import dynamic_pressure, run_dynamic_pressure
from tests.algorithms.conftest import hourly


def test_stalta_triggers_on_an_arrival(timed):
    fs = 100
    rng = np.random.default_rng(0)
    x = rng.normal(0, 1, 120 * fs)
    x[60 * fs : 63 * fs] += 20 * np.sin(np.arange(3 * fs) / 3)
    r = timed(sta_lta, x, fs, 30 * fs)
    trig = triggers(r, 3.5, 1.5)
    assert len(trig) == 1 and 59.9 * fs <= trig[0][0] <= 60.5 * fs
    out = run_stalta([{"sampling_rate": fs, "start": "2021-02-07T05:00:00Z", "components": {"Z": list(x)}}], {})
    assert out["quantities"]["event_count"]["value"] == 1 and out["events"][0]["start"].startswith("2021-02-07T05:01:00")
    assert sta_lta(x * 7, fs, 30 * fs) == pytest.approx(r)  # scale invariant


def test_dynamic_pressure():
    assert dynamic_pressure(5, 400) == pytest.approx(1.338, abs=1e-3)
    d = {"times": hourly(3), "variables": {"speed": {"values": [400.0, 800.0, None], "unit": "km/s"}, "density": {"values": [5.0, 20.0, 3.0], "unit": "1/cm^3"}}}
    out = run_dynamic_pressure([d], {})
    assert out["quantities"]["peak_dynamic_pressure"]["value"] == pytest.approx(21.41, abs=0.01) and out["variables"]["dynamic_pressure"]["values"][2] is None
    with pytest.raises(ValueError):
        run_dynamic_pressure([{**d, "variables": {**d["variables"], "speed": {"values": [1.0, 1.0, 1.0], "unit": "m/s"}}}], {})


def test_wind_rose(timed):
    rose = wind_rose([5, 5, 1, 12], [0, 350, 90, 180])
    assert rose[0][2] == 0.5 and rose[4][0] == 0.25 and rose[8][5] == 0.25 and sum(map(sum, rose)) == pytest.approx(1)
    n = 200_000
    rng = np.random.default_rng(1)
    d = {"variables": {"wind_speed_10m": {"values": list(rng.uniform(0, 12, n)), "unit": "m/s"}, "wind_direction_10m": {"values": list(rng.normal(225, 10, n) % 360), "unit": "deg"}}}
    out = timed(run_wind_rose, [d], {})
    assert out["quantities"]["prevailing_direction"]["value"] == "SW" and len(out["bins"]) == 16


@pytest.mark.parametrize(("pm", "standard", "index", "name"), [(9.0, "US EPA", 50, "Good"), (35.4, "US EPA", 100, "Moderate"), (180.0, "US EPA", 255, "Very unhealthy"), (45.0, "CPCB India", 75, "Satisfactory"), (300.0, "CPCB India", 439, "Severe")])
def test_aqi_breakpoints(pm, standard, index, name):
    assert aqi(pm, standard) == (index, name)


def test_aqi_names_its_standard():
    d = {"times": hourly(24), "variables": {"pm2_5": {"values": [180.0] * 24, "unit": "ug/m^3"}}}
    assert run_aqi_category([d], {"country": "IN"})["standard"] == "CPCB India"
    us = run_aqi_category([d], {})
    assert us["standard"] == "US EPA" and us["quantities"]["category"]["value"] == "Very unhealthy"
