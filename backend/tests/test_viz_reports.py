import pytest
from icurus.findings.model import Display, Finding, Provenance, Validity, Value
from icurus.viz.compose import compose_visuals
from icurus.viz.interpretation import generate_interpretation
from icurus.viz.spec import VisualSpec


def test_scientific_interpretation_timeseries():
    f = Finding(
        title="Sea surface temperature",
        kind="quantity",
        value=Value(magnitude=29.4, unit="celsius"),
        display=Display(value="29.4 °C", sentence="The sea temperature reached 29.4 °C."),
        provenance=Provenance(task="t_sst", capability="c_sst", sources=["s_ostia"], tag="measured"),
        validity=Validity(status="pass", checks=[]),
        importance=1.0,
    )
    raw = {
        "series": {
            "times": ["2024-07-01", "2024-07-02", "2024-07-03"],
            "values": [28.5, 29.0, 29.4],
            "unit": "celsius",
        },
        "measurand": "sst",
    }
    visuals = compose_visuals("deep", [f], {"t_sst": raw})
    assert len(visuals) >= 1
    v = visuals[0]
    assert v.interpretation is not None
    assert "increased from 28.5 celsius to 29.4 celsius" in v.interpretation.key_observation
    assert v.interpretation.numerical_values["min"] == 28.5
    assert v.interpretation.numerical_values["max"] == 29.4
    assert v.interpretation.numerical_values["delta"] == 0.9


def test_scientific_interpretation_earthquake_3d():
    f = Finding(
        title="Recent earthquake events",
        kind="quantity",
        value=Value(magnitude=4.2, unit="count"),
        display=Display(value="3 events", sentence="Three seismic events were catalogued."),
        provenance=Provenance(task="t_eq", capability="c_usgs", sources=["s_usgs"], tag="catalogue"),
        validity=Validity(status="pass", checks=[]),
        importance=1.0,
    )
    raw = {
        "events": [
            {"time": "2024-07-10T12:00:00", "lat": 30.55, "lon": 79.56, "depth_km": 10.2, "magnitude": 3.8},
            {"time": "2024-07-11T08:30:00", "lat": 30.58, "lon": 79.59, "depth_km": 15.6, "magnitude": 4.5},
            {"time": "2024-07-12T14:15:00", "lat": 30.52, "lon": 79.51, "depth_km": 8.4, "magnitude": 3.2},
        ]
    }
    visuals = compose_visuals("deep", [f], {"t_eq": raw})
    # Should contain primary (map_points) and secondary (scatter_3d)
    types = [v.type for v in visuals]
    assert "map_points" in types
    assert "scatter_3d" in types

    s3d = next(v for v in visuals if v.type == "scatter_3d")
    assert s3d.render.client == "three"
    assert s3d.three_d is not None
    assert s3d.three_d.type == "scatter"
    assert s3d.three_d.z_field == "depth_km"
    assert s3d.interpretation is not None
    assert s3d.interpretation.numerical_values["max_magnitude"] == 4.5
    assert s3d.interpretation.numerical_values["shallowest_depth_km"] == 8.4
