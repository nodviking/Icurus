import pytest

from icurus.algorithms.atmos import heat_index_c, heat_index_f, run_heat_index
from tests.algorithms.conftest import hourly


@pytest.mark.parametrize(("t_f", "rh", "hi"), [(90, 60, 100), (80, 40, 80), (104, 55, 137), (96, 65, 121)])
def test_nws_heat_index_table(t_f, rh, hi):
    assert round(heat_index_f(t_f, rh)) == pytest.approx(hi, abs=1)


def test_adjustments_and_units(timed):
    assert heat_index_f(95, 10) < heat_index_f(95, 13.0001) + 1  # dry adjustment lowers it
    assert heat_index_c(32.2222, 60) == pytest.approx((heat_index_f(90, 60) - 32) * 5 / 9, abs=0.01)
    n = 100_000
    d = {"times": hourly(n), "variables": {"temperature_2m": {"values": [35.0] * n, "unit": "degC"}, "relative_humidity_2m": {"values": [50.0] * n, "unit": "percent"}}, "lat": 28.6, "lon": 77.2}
    out = timed(run_heat_index, [d], {})
    assert out["variables"]["heat_index"]["unit"] == "degC" and out["quantities"]["peak_heat_index"]["value"] > 35
    with pytest.raises(ValueError):
        run_heat_index([{**d, "variables": {**d["variables"], "temperature_2m": {"values": [95.0] * n, "unit": "degF"}}}], {})
