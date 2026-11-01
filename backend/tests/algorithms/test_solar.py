import pytest

from icurus.algorithms.solar import (
    flare_class,
    g_scale,
    r_scale,
    run_flare_class,
    run_noaa_scales,
    run_storm_rank,
    s_scale,
)
from tests.algorithms.conftest import hourly


@pytest.mark.parametrize(("flux", "cls"), [(3.2e-5, "M3.2"), (1e-4, "X1.0"), (2e-3, "X20.0"), (4.5e-7, "B4.5"), (1e-6, "C1.0"), (9.99e-6, "C9.9")])
def test_flare_class_published_examples(flux, cls):
    assert flare_class(flux) == cls


def test_noaa_scales():
    assert g_scale(9) == ("G5", "extreme") and g_scale(5) == ("G1", "minor") and g_scale(4.67) == (None, None)
    assert g_scale(8.67) == ("G4", "severe")  # Kp 9- is G4
    assert r_scale(1e-5) == ("R1", "minor") and r_scale(2e-3) == ("R5", "extreme")
    assert s_scale(10) == ("S1", "minor") and s_scale(1e5) == ("S5", "extreme")
    out = run_noaa_scales([{"times": hourly(3), "values": [5.0, 9.0, 8.0], "unit": "1", "measurand": "kp"}], {})
    assert out["quantities"]["scale"]["value"] == "G5" and out["quantities"]["peak"]["at"] == hourly(3)[1]


def test_flare_detection_in_flux(timed):
    v = [1e-6] * 10 + [2e-5, 3.2e-5, 1e-5] + [1e-6] * 10 + [1.2e-4] + [1e-6] * 5
    out = run_flare_class([{"times": hourly(len(v)), "values": v, "unit": "W/m^2", "measurand": "xray_flux"}], {})
    assert [e["class"] for e in out["events"]] == ["M3.2", "X1.2"] and out["quantities"]["peak_class"]["value"] == "X1.2"
    n = 100_000
    timed(run_flare_class, [{"times": hourly(n), "values": [1e-6] * n, "unit": "W/m^2", "measurand": "xray_flux"}], {})


def test_storm_rank_since():
    record = {"times": ["2003-10-29T00:00:00Z", "2003-10-30T00:00:00Z", "2015-03-17T00:00:00Z", "2024-05-10T00:00:00Z"], "values": [9.0, 9.0, 7.67, 9.0]}
    storm = {"times": ["2024-05-10T00:00:00Z", "2024-05-10T21:00:00Z"], "values": [8.0, 9.0], "unit": "1"}
    out = run_storm_rank([storm, record], {})
    assert out["quantities"]["rank"]["value"] == 1 and out["last_as_strong"] == "2003-10-30" and out["quantities"]["days_at_least_as_strong"]["value"] == 2
    with pytest.raises(ValueError):
        run_storm_rank([storm], {})
