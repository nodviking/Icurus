"""The trust layer on synthetic data: checks, partition (R-6), area integrity (CC-8) and grade."""

import math
from datetime import date

import numpy as np
import pytest

from icurus.engine import checks as cc
from icurus.engine.analysis import ChangeSpec, DateInputs, analyse_change
from icurus.engine.geo import Grid, buffer_km, geodesic_area_km2
from icurus.engine.trust import CheckOutcome, grade_with_caps, trust_grade

JOSHIMATH = {"type": "Point", "coordinates": [79.5644, 30.5550]}


def oc(i, s):
    return CheckOutcome(i, s, "")


def test_grade_rule_is_the_documented_one():
    allpass = [oc(f"CC-{i}", "pass") for i in (1, 2, 3, 4, 5, 6, 8)]
    assert trust_grade(allpass, 0.95, 0.01) == "A"
    assert trust_grade(allpass, 0.95, 0.10) == "B"
    two_warn = [oc("CC-2", "warn"), oc("CC-6", "warn"), oc("CC-1", "pass"), oc("CC-8", "pass")]
    assert trust_grade(two_warn, 0.8, 0.2) == "B"
    assert trust_grade(two_warn + [oc("CC-3", "warn")], 0.8, 0.2) == "C"
    assert trust_grade([oc("CC-2", "fail"), oc("CC-3", "fail")], 0.95, 0.0) == "D"
    assert trust_grade(allpass, 0.45, 0.0) == "D"
    assert trust_grade([oc("CC-8", "fail")], 1.0, 0.0) == "D"
    # R-5: could not run caps at C
    assert grade_with_caps([oc("CC-1", "pass"), oc("CC-2", "could_not_run")], 0.95, 0.0) == "C"


def test_season_is_circular():
    assert cc.circular_doy_diff(date(2022, 12, 20), date(2023, 1, 10)) == 21
    assert cc.cc3_season(date(2022, 10, 20), date(2024, 10, 28)).status == "pass"
    assert cc.cc3_season(date(2022, 10, 1), date(2024, 11, 25)).status == "warn"
    assert cc.cc3_season(date(2022, 4, 1), date(2024, 10, 1)).status == "fail"


def test_slope_aspect_and_illumination_of_a_plane():
    # a plane rising to the east by 1 m per metre: 45° slope facing west
    res = 10.0
    dem = np.tile(np.arange(50) * res, (50, 1)).astype(float)
    slope, aspect = cc.slope_aspect(dem, res)
    assert math.degrees(slope[25, 25]) == pytest.approx(45, abs=0.01)
    assert math.degrees(aspect[25, 25]) == pytest.approx(270, abs=0.01)
    # sun from the west at 45° elevation shines straight onto the slope
    assert cc.cos_incidence(slope, aspect, 45, 270)[25, 25] == pytest.approx(1.0, abs=1e-6)


def test_cast_shadow_behind_a_ridge():
    dem = np.zeros((40, 80))
    dem[:, 20] = 500.0  # a north-south wall
    # sun low in the west: pixels just east of the wall are shadowed, far ones and west ones are not
    sh = cc.cast_shadow(dem, 10.0, sun_zenith_deg=80, sun_azimuth_deg=270)
    assert sh[20, 25] and sh[20, 40] and not sh[20, 10]


def test_grid_pixel_areas_reconcile_with_the_polygon():
    region = buffer_km(JOSHIMATH, 5)
    poly = geodesic_area_km2(region)
    assert poly == pytest.approx(math.pi * 25, rel=0.01)
    g = Grid.for_region(region, 10)
    mask = g.region_mask(region)
    px = g.pixel_area_km2()
    # centre-point rule: the pixel sum is within a boundary strip of the polygon area
    assert float(px[mask].sum()) == pytest.approx(poly, rel=0.005)


def make_scene(seed=0):
    rng = np.random.default_rng(seed)
    n = 200
    region = np.zeros((n, n), bool)
    region[10:190, 10:190] = True
    px = np.full((n, n), 1e-4)  # 10 m pixels
    ndvi_a = np.full((n, n), 0.7) + rng.normal(0, 0.01, (n, n))
    ndvi_b = ndvi_a.copy()
    ndvi_b[50:100, 50:100] -= 0.4  # real loss on flat ground: 2500 px = 0.25 km²
    ndvi_b[120:140, 120:150] -= 0.4  # loss on the steep slope: 600 px
    scl_a = np.full((n, n), 4)
    scl_b = np.full((n, n), 4)
    scl_b[10:20, 10:60] = 9  # a cloud
    dem = np.zeros((n, n))
    dem[:, 110:] = (np.arange(n - 110) * 10.0)[None, :] * 1.5  # steep slope to the east
    green = np.full((n, n), 0.08)
    swir = np.full((n, n), 0.2)
    green_b = green.copy()
    green_b[160:170, 120:150] = 0.6  # snow on the slope on the second date (inside the loss? no)
    return region, px, ndvi_a, ndvi_b, scl_a, scl_b, dem, green, swir, green_b


def test_partition_adds_up_and_checks_explain_slope_loss():
    region, px, ndvi_a, ndvi_b, scl_a, scl_b, dem, green, swir, green_b = make_scene()
    a = DateInputs(ndvi_a, date(2022, 10, 24), scl_a, green, swir, sun_zenith=45, sun_azimuth=160, meta={})
    b = DateInputs(ndvi_b, date(2024, 10, 28), scl_b, green_b, swir, sun_zenith=58, sun_azimuth=165, meta={})
    sensors = [{"platform": "Sentinel-2A", "collection": "sentinel-2-l2a", "baseline": "05.09"}, {"platform": "Sentinel-2B", "collection": "sentinel-2-l2a", "baseline": "05.10", "harmonised_by": "baseline 04.00 offset"}]
    out = analyse_change(a, b, region, px, ChangeSpec(), dem, 10.0, region_polygon_km2=float(px[region].sum()), sensors=sensors)
    v = out.values
    status = {c.id: c.status for c in out.checks}
    assert status["CC-8"] == "pass"
    assert v["before_checks_km2"] == pytest.approx((2500 + 600) * 1e-4, rel=1e-6)
    # the steep-slope loss is explained by CC-2, the flat loss is not
    assert v["explained_by_check_km2"]["CC-2"] == pytest.approx(600 * 1e-4, rel=1e-6)
    assert v["after_checks_km2"] == pytest.approx(2500 * 1e-4, rel=1e-6)
    assert status["CC-2"] == "warn" and status["CC-3"] == "pass" and status["CC-1"] == "pass"
    total = v["after_checks_km2"] + v["explained_by_checks_km2"] + v["opposite_km2"] + v["stable_km2"] + v["no_valid_data_km2"]
    assert total == pytest.approx(v["region_km2"], rel=1e-12)
    assert out.grade == "B"
    assert any(r["check"] == "CC-2" for r in out.reasons["why_not_a"])


def test_missing_dem_caps_the_grade_at_c():
    region, px, ndvi_a, _ndvi_b, scl_a, _scl_b, _, green, swir, _green_b = make_scene()
    ndvi_b = ndvi_a.copy()
    a = DateInputs(ndvi_a, date(2022, 10, 24), scl_a, green, swir, 45, 160)
    b = DateInputs(ndvi_b, date(2024, 10, 28), scl_a, green, swir, 46, 161)
    out = analyse_change(a, b, region, px, ChangeSpec(), None, 10.0, float(px[region].sum()), [{"platform": "Sentinel-2A", "collection": "s2"}])
    assert {c.id: c.status for c in out.checks}["CC-2"] == "could_not_run"
    assert out.grade == "C"


def test_reprocessed_duplicates_are_dropped():
    from icurus.engine.catalogue import group_by_day

    a = {"id": "S2A_X_20221028T174747", "properties": {"datetime": "2022-10-28T05:19:31Z", "s2:mgrs_tile": "44RLU", "platform": "Sentinel-2A", "s2:processing_baseline": "04.00"}}
    b = {"id": "S2A_X_20240801T073449", "properties": {"datetime": "2022-10-28T05:19:31Z", "s2:mgrs_tile": "44RLU", "platform": "Sentinel-2A", "s2:processing_baseline": "05.10"}}
    c = {"id": "S2A_Y", "properties": {"datetime": "2022-10-28T05:19:35Z", "s2:mgrs_tile": "44RLV", "platform": "Sentinel-2A", "s2:processing_baseline": "04.00"}}
    days = group_by_day([a, b, c])
    assert [i["id"] for i in days["2022-10-28"]] == ["S2A_X_20240801T073449", "S2A_Y"]


def test_scene_footprint_gaps_are_not_valid():
    from icurus.engine.catalogue import valid_scl

    scl = np.array([[4, 4, np.nan], [9, 0, np.nan]], dtype="float32")
    assert valid_scl(scl).tolist() == [[True, True, False], [False, False, False]]
