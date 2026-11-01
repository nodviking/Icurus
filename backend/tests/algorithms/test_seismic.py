import math
import random

import pytest

from icurus.algorithms.seismic import (
    b_value,
    energy_j,
    mc_maxc,
    monthly_counts,
    run_event_rate_trend,
    run_gr_bvalue,
    run_seismic_energy,
)


def gr_sample(n: int, b: float = 1.0, mmin: float = 2.0, seed: int = 5) -> list[float]:
    """Magnitudes from a Gutenberg-Richter law, rounded to 0.1 as catalogues are."""
    r = random.Random(seed)
    beta = b * math.log(10)
    return [round(mmin - 0.05 + r.expovariate(beta), 1) for _ in range(n)]


def test_aki_known_answer():
    # mean M = 3.0, Mc = 2.5, dM = 0.1: b = log10(e) / (3.0 - 2.45)
    b, s, n = b_value([2.5, 3.0, 3.5, 2.5, 3.5], 2.5)
    assert b == pytest.approx(math.log10(math.e) / 0.55) and s == pytest.approx(b / math.sqrt(5)) and n == 5


def test_recovers_b_from_a_synthetic_catalogue(timed):
    mags = gr_sample(20000)
    out = timed(run_gr_bvalue, [{"events": [{"magnitude": m} for m in mags]}], {})
    q = out["quantities"]
    assert q["b_value"]["value"] == pytest.approx(1.0, abs=0.06) and q["n"]["unit"] == "count" and not out["warnings"]
    assert mc_maxc(mags) == pytest.approx(2.2)  # most frequent bin 2.0 plus 0.2
    small = run_gr_bvalue([{"events": [{"magnitude": m} for m in mags[:40]]}], {"mc": 2.0})
    assert small["warnings"]


def test_energy():
    assert energy_j(6.0) == pytest.approx(10**13.8)
    out = run_seismic_energy([{"events": [{"magnitude": 6.0}, {"magnitude": 4.0}]}], {})
    assert out["quantities"]["energy"]["unit"] == "J" and out["quantities"]["largest_event_share"]["value"] > 0.99


def test_monthly_rate_trend_and_aftershocks():
    events = []
    for y in range(2018, 2024):
        for m in range(1, 13):
            k = 2 if y < 2021 else 6
            events += [{"id": f"e{y}{m}{i}", "time": f"{y}-{m:02d}-1{i}T00:00:00Z", "magnitude": 3.0} for i in range(k)]
    events.append({"id": "big", "time": "2022-06-01T00:00:00Z", "magnitude": 6.0})
    events += [{"id": f"a{i}", "time": f"2022-06-0{2 + i % 7}T00:00:00Z", "magnitude": 3.1} for i in range(40)]
    events.sort(key=lambda e: e["time"])
    out = run_event_rate_trend([{"events": events}], {"mc": 2.5, "start": "2018-01-01T00:00:00", "end": "2023-12-31T00:00:00"})
    q = out["quantities"]
    assert q["months"]["value"] == 72 and q["p_value"]["value"] < 0.01 and q["rate_slope"]["value"] > 0
    assert out["aftershock_sequences"] and out["aftershock_sequences"][0]["mainshock"] == "big"
    times, counts = monthly_counts(events, 2.5, "2018-01-01T00:00:00", "2018-03-01T00:00:00")
    assert counts == [2, 2, 2] and times[0] == "2018-01-01T00:00:00Z"
