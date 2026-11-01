from icurus.algorithms.events import run_threshold_events, threshold_events
from tests.algorithms.conftest import hourly


def test_known_answer():
    v = [1, 6, 7, 6, 1, 6, 1, 9, 9, 9, 9, 1]
    ev = threshold_events(hourly(12), v, 5, min_samples=3)
    assert [(e["start"][11:16], e["end"][11:16], e["peak_value"], e["samples"]) for e in ev] == [("01:00", "03:00", 7, 3), ("07:00", "10:00", 9, 4)]
    assert ev[1]["duration_s"] == 3 * 3600


def test_properties_series_end_and_below(timed):
    ev = threshold_events(hourly(5), [0, 0, 6, 6, 6], 5, min_samples=2)
    assert ev and ev[0]["end"] == hourly(5)[-1]
    low = threshold_events(hourly(4), [5, 1, 1, 5], 2, min_samples=2, above=False)
    assert len(low) == 1 and low[0]["peak_value"] == 1
    n = 200_000
    out = timed(run_threshold_events, [{"times": hourly(n), "values": [i % 100 for i in range(n)], "unit": "degC"}], {"threshold": 95, "min_samples": 2})
    assert out["quantities"]["event_count"]["value"] == n // 100
