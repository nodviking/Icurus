import random

import pytest

from icurus.algorithms.trend import run_sen_slope, sen_slope
from tests.algorithms.conftest import monthly


def test_known_answer_linear_series():
    med, lo, hi = sen_slope([3 + 0.2 * i for i in range(30)])
    assert med == pytest.approx(0.2) and lo == pytest.approx(0.2) and hi == pytest.approx(0.2)


def test_robust_to_an_outlier_and_order_of_noise():
    x = [0.5 * i for i in range(40)]
    x[10] = 1000
    med, lo, hi = sen_slope(x)
    assert med == pytest.approx(0.5, abs=0.02) and lo <= med <= hi


def test_adapter_converts_to_per_decade(timed):
    r = random.Random(4)
    vals = [15 + 0.002 * i + r.gauss(0, 0.3) for i in range(12 * 60)]  # 0.002 per month = 0.24 per decade
    out = timed(run_sen_slope, [{"times": monthly(1960, vals), "values": vals, "unit": "degC", "measurand": "temperature"}], {"prewhiten": False})
    s = out["quantities"]["slope"]
    assert s["unit"] == "degC/decade" and s["value"] == pytest.approx(0.24, abs=0.03)
    assert s["uncertainty"]["low"] < s["value"] < s["uncertainty"]["high"]
