import pytest

from icurus.algorithms.anomaly import run_anomaly
from tests.algorithms.conftest import monthly


def _series(years: int, start: int = 1991, bump: float = 0.0):
    vals = []
    for y in range(years):
        for m in range(12):
            vals.append(20 + m + (0.5 if y % 2 else -0.5) + (bump if start + y == 2026 else 0))
    return monthly(start, vals), vals


def test_known_answer():
    t, v = _series(36)  # 1991 to 2026; baseline month mean = 20 + m, sd from +-0.5
    v[-1] += 2.0  # December 2026: 2 above the alternating value
    out = run_anomaly([{"times": t, "values": v, "unit": "degC"}], {"baseline": [1991, 2020]})
    a = out["quantities"]["anomaly"]
    assert a["unit"] == "delta_degC" and a["value"] == pytest.approx(2.5) and a["at"] == t[-1]
    assert out["quantities"]["z_score"]["value"] == pytest.approx(2.5 / 0.5085, rel=0.01)
    assert out["baseline"] == {"start": 1991, "end": 2020, "by": "month", "min_years": 30}


def test_shift_invariance_and_separate_baseline_input(timed):
    t, v = _series(36)
    shifted = [x + 100 for x in v]
    a1 = run_anomaly([{"times": t, "values": v, "unit": "degC"}], {})["series"]["anomaly"]
    a2 = run_anomaly([{"times": t, "values": shifted, "unit": "degC"}], {})["series"]["anomaly"]
    assert a1 == pytest.approx(a2)
    recent = {"times": t[-12:], "values": v[-12:], "unit": "degC"}
    out = timed(run_anomaly, [recent, {"times": t, "values": v, "unit": "degC"}], {})
    assert len(out["series"]["anomaly"]) == 12
    with pytest.raises(ValueError, match="baseline"):
        run_anomaly([recent], {})
