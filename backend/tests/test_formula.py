import numpy as np
import pytest

from icurus.engine.formula import FormulaError, evaluate, output_range, parse

B = {"nir": np.array([0.5, 0.3, 0.0]), "red": np.array([0.1, 0.3, 0.0])}


def test_savi_matches_the_formula():
    v = evaluate("(nir - red) / (nir + red + L) * (1 + L)", B, {"L": 0.5})
    assert v[0] == pytest.approx((0.4 / 1.1) * 1.5, rel=1e-6)


def test_division_by_zero_gives_no_data():
    v = evaluate("(nir - red) / (nir + red)", B, {})
    assert np.isnan(v[2]) and v[1] == 0


def test_where_and_functions():
    v = evaluate("where(nir > 0.4, 1, 0) + clip(red * 10, 0, 2) + abs(-1) + max(nir, red, 0.2)", B, {})
    assert v.tolist() == pytest.approx([1 + 1 + 1 + 0.5, 0 + 2 + 1 + 0.3, 0 + 0 + 1 + 0.2])


def test_errors_name_the_problem_and_offer_a_fix():
    with pytest.raises(FormulaError) as e:
        parse("(nri - red) / (nir + red)", {"nir", "red"})
    assert e.value.position == 1 and e.value.suggestion == "nir" and "Did you mean `nir`" in e.value.message
    with pytest.raises(FormulaError, match="only as the first argument of where|only inside where"):
        parse("nir > red", {"nir", "red"})
    with pytest.raises(FormulaError, match="takes 3 arguments"):
        parse("clip(nir, 0)", {"nir"})
    with pytest.raises(FormulaError, match="Unknown function"):
        parse("__import__(nir)", {"nir"})
    with pytest.raises(FormulaError):
        parse("nir; import os", {"nir"})


def test_output_range_estimate():
    lo, hi = output_range("(nir - red) / (nir + red)", {}, ["nir", "red"])
    assert -1.01 <= lo < -0.8 and 0.8 < hi <= 1.01
