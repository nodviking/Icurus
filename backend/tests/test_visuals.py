"""WP-15: the visual composer and the static renderer (ICU-BE-003 §16, Table 31)."""

import pytest

from icurus.findings.model import Display, Finding, Provenance, Validity, Value
from icurus.viz.compose import RULES, compose_visuals, shape_of, visual_for
from icurus.viz.spec import VisualSpec
from icurus.viz.static import render

T = [f"2024-05-{d:02d}T00:00:00Z" for d in range(1, 11)]


def finding(task="t1", unit="1", kind="quantity", importance=0.5, status="unchecked", title="Value"):
    return Finding(kind=kind, title=title, value=Value(magnitude=3.0, unit=unit), display=Display(value="3.00", sentence="3.00"), provenance=Provenance(tag="derived", capability="algo.x", task=task), validity=Validity(status=status), importance=importance)


GRID = [[0.1 * (i + j) for j in range(6)] for i in range(5)]
FIXTURES = {
    "single_quantity": {"quantities": {"x": {"value": 3, "unit": "1"}}},
    "timeseries_one": {"series": {"times": T, "values": list(range(10)), "unit": "1"}, "measurand": "kp"},
    "timeseries_many": {"kind": "point_timeseries", "times": T, "variables": {"t": {"values": list(range(10)), "unit": "degC"}, "rh": {"values": list(range(10)), "unit": "percent"}}},
    "event_list": {"events": [{"start": T[1], "peak_time": T[2], "peak_value": 5.0}, {"start": T[6], "peak_time": T[7], "peak_value": 7.0}]},
    "distribution": {"kind": "distribution", "bins": [[1, 4], [2, 6], [3, 2]], "bin_columns": ["x", "count"]},
    "power_law": {"kind": "distribution", "power_law": True, "bins": [[1, 100], [2, 25], [4, 6]], "fit": {"a": 100, "slope": -2}},
    "spectrum": {"kind": "spectrum", "bins": [[1, 0.1], [2, 0.9], [3, 0.2]]},
    "earth_raster": {"grid": GRID, "frame": "earth_geographic"},
    "earth_points": {"events": [{"time": T[0], "lat": 30.5, "lon": 79.5, "magnitude": 4.1, "depth_km": 10}, {"time": T[3], "lat": 30.6, "lon": 79.6, "magnitude": 3.2, "depth_km": 12}]},
    "sun_raster": {"grid": GRID, "frame": "heliographic"},
    "lunar_tile": {"grid": GRID, "frame": "selenographic"},
    "sky_object": {"grid": GRID, "frame": "sky_icrs"},
    "seismogram": {"waveform": {"times": T, "values": [0, 1, -1, 2, -2, 0, 1, 0, -1, 0], "component": "Z"}},
    "categorical": {"kind": "category", "quantities": {"smooth": {"value": 0.1, "unit": "1"}, "featured": {"value": 0.8, "unit": "1"}, "artifact": {"value": 0.1, "unit": "1"}}},
    "two_periods": {"periods": [{"label": "2022", "value": 4.8}, {"label": "2024", "value": 2.7}]},
    "direction": {"kind": "point_timeseries", "times": T, "variables": {"wind_direction_10m": {"values": [10 * i for i in range(10)], "unit": "deg"}, "wind_speed_10m": {"values": list(range(10)), "unit": "m/s"}}},
    "climate_record": {"series": {"times": [f"{y}-01-01T00:00:00Z" for y in range(1950, 2025)], "values": [0.01 * i for i in range(75)], "unit": "delta_degC"}, "baseline": {"start": 1991, "end": 2020}},
}


def test_every_row_of_table_31_has_a_fixture():
    assert set(FIXTURES) == set(RULES)


@pytest.mark.parametrize("shape", list(RULES))
def test_finding_shape_gives_the_table_31_visual(shape):
    raw = FIXTURES[shape]
    f = finding()
    assert shape_of(raw, f) == shape
    v = visual_for(shape, f, raw)
    assert v.type == RULES[shape][0]
    assert v.accessibility.summary and v.table and v.table["rows"]
    for i, extra in enumerate(RULES[shape][1], 1):
        assert visual_for(shape, f, raw, secondary=i).type == extra


@pytest.mark.parametrize("shape", list(RULES))
def test_static_pngs_render_for_every_type(shape):
    raw = FIXTURES[shape]
    for i in range(len(RULES[shape][1]) + 1):
        png = render(visual_for(shape, finding(), raw, secondary=i))
        assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 2000


def test_kp_has_labelled_thresholds_and_anomalies_diverge():
    v = visual_for("timeseries_one", finding(), FIXTURES["timeseries_one"])
    assert v.encoding["y_scale"] == {"domain": [0, 9]} and v.encoding["thresholds"][-1] == {"value": 9, "label": "G5"}
    c = visual_for("climate_record", finding(unit="delta_degC"), FIXTURES["climate_record"])
    assert c.encoding["colour"] == {"scheme": "vik", "kind": "diverging", "centre": 0}
    assert "from" in c.accessibility.summary and c.units["y"] == "°C"
    assert "pie" not in str(VisualSpec.model_json_schema()["properties"]["type"])


def _many(n):
    shapes = ["timeseries_one", "event_list", "categorical", "distribution", "power_law", "spectrum", "earth_points", "two_periods", "seismogram", "climate_record", "direction"]
    fs, raws = [], {}
    for i in range(n):
        tid = f"t{i}"
        raws[tid] = FIXTURES[shapes[i % len(shapes)]]
        fs.append(finding(task=tid, importance=1 - i / 100))
    return fs, raws


def test_budget_per_mode():
    fs, raws = _many(11)
    base = compose_visuals("base", fs, raws, {"name": "Joshimath", "geometry": {"type": "Polygon", "coordinates": [[[79.5, 30.5], [79.6, 30.5], [79.6, 30.6], [79.5, 30.5]]]}})
    assert [v.type for v in base] == ["line", "map_region"]  # the most important visual plus a small map
    mild = compose_visuals("mild", fs, raws)
    assert 2 <= len(mild) <= 4
    deep = compose_visuals("deep", fs, raws)
    assert 6 <= len(deep) <= 12


def test_failed_findings_are_not_shown():
    fs, raws = _many(2)
    fs[0] = fs[0].model_copy(update={"validity": Validity(status="fail")})
    out = compose_visuals("mild", fs, raws)
    assert all(v.data.finding != fs[0].id for v in out)
