import random

import pytest

from icurus.algorithms.trend import mann_kendall, run_mann_kendall
from tests.algorithms.conftest import monthly


def test_known_answer_strictly_increasing():
    # n = 10, no ties: S = 45, Var(S) = 10*9*25/18 = 125, Z = 44/sqrt(125)
    mk = mann_kendall(list(range(10)), prewhiten=False)
    assert (mk.s, mk.var_s) == (45, 125.0)
    assert mk.z == pytest.approx(3.9355, abs=1e-4) and mk.p == pytest.approx(8.30e-5, rel=0.01)


def test_tie_correction():
    # one group of 3 ties: Var(S) = (n(n-1)(2n+5) - 3*2*11) / 18
    mk = mann_kendall([1, 2, 2, 2, 3, 4, 5], prewhiten=False)
    assert mk.var_s == pytest.approx((7 * 6 * 19 - 66) / 18)


def test_properties_sign_flip_and_no_trend():
    x = [random.Random(1).gauss(0, 1) + 0.05 * i for i in range(60)]
    up, down = mann_kendall(x, prewhiten=False), mann_kendall([-v for v in x], prewhiten=False)
    assert up.s == -down.s and up.p == pytest.approx(down.p)
    flat = mann_kendall([random.Random(2).gauss(0, 1) for _ in range(200)], prewhiten=False)
    assert flat.p > 0.01


def test_prewhitening_for_autocorrelated_series():
    r = random.Random(3)
    x, prev = [], 0.0
    for _ in range(300):
        prev = 0.8 * prev + r.gauss(0, 1)
        x.append(prev)
    mk = mann_kendall(x)
    assert mk.prewhitened and mk.lag1 > 0.5 and mk.n == 299


def test_adapter_units_and_performance(timed):
    vals = [0.01 * i for i in range(5000)]
    out = timed(run_mann_kendall, [{"times": monthly(1900, vals), "values": vals, "unit": "degC", "measurand": "temperature"}], {"prewhiten": False}, limit_s=5)
    assert out["direction"] == "increasing" and out["quantities"]["n"]["unit"] == "count" and out["input_unit"] == "degC"
