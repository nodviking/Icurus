"""Daily contract tests against the live sources (ICU-BE-003 p. 46). Skipped by default; run with
`pytest -m live tests/test_connectors_live.py`. They check the URL answers and the parsed shape,
not values."""

from datetime import UTC, datetime, timedelta

import pytest

from icurus.core.storage import store
from icurus.data.base import Limiter, set_limiter
from icurus.data.connectors import CONNECTORS
from icurus.understand.timeparse import Interval

pytestmark = pytest.mark.live

NOW = datetime.now(UTC)
JOSHIMATH = {"name": "Joshimath", "coordinates": {"lat": 30.555, "lon": 79.565}}
DELHI = {"name": "Delhi", "coordinates": {"lat": 28.61, "lon": 77.21}}
CHENNAI = {"name": "Chennai coast", "coordinates": {"lat": 13.08, "lon": 80.4}}


@pytest.fixture(autouse=True)
def fresh():
    store().delete_prefix("cache/data/")
    set_limiter(Limiter())
    yield
    set_limiter(None)


CASES = [
    ("data.swpc.kp", None, Interval(NOW - timedelta(days=1), NOW, "last day")),
    ("data.swpc.kp", None, Interval(datetime(2024, 5, 10, tzinfo=UTC), datetime(2024, 5, 12, tzinfo=UTC), "storm")),
    ("data.swpc.goes_xray", None, Interval(NOW - timedelta(hours=6), NOW, "6 h")),
    ("data.swpc.solar_wind", None, Interval(NOW - timedelta(hours=6), NOW, "6 h")),
    ("data.swpc.solar_regions", None, None),
    ("data.swpc.aurora", None, None),
    ("data.swpc.alerts", None, Interval(NOW - timedelta(days=7), NOW, "week")),
    ("data.usgs.catalogue", JOSHIMATH, Interval(datetime(2020, 1, 1, tzinfo=UTC), datetime(2021, 1, 1, tzinfo=UTC), "2020")),
    ("data.fdsn.stations", {"name": "Albuquerque", "coordinates": {"lat": 34.95, "lon": -106.46}}, Interval(datetime(2024, 1, 1, tzinfo=UTC), datetime(2024, 2, 1, tzinfo=UTC), "Jan 2024")),
    ("data.openmeteo.forecast", DELHI, None),
    ("data.openmeteo.archive", DELHI, Interval(datetime(2024, 1, 1, tzinfo=UTC), datetime(2024, 2, 1, tzinfo=UTC), "Jan 2024")),
    ("data.gml.co2", None, Interval(datetime(2020, 1, 1, tzinfo=UTC), NOW, "since 2020")),
    ("data.gistemp.global", None, Interval(datetime(2020, 1, 1, tzinfo=UTC), NOW, "since 2020")),
    ("data.cpc.oni", None, Interval(datetime(2020, 1, 1, tzinfo=UTC), NOW, "since 2020")),
    ("data.openmeteo.marine", CHENNAI, None),
    ("data.openmeteo.air_quality", DELHI, None),
    ("data.openmeteo.flood", {"name": "Silchar", "coordinates": {"lat": 24.83, "lon": 92.78}}, None),
    ("data.openmeteo.climate", DELHI, Interval(datetime(2050, 7, 1, tzinfo=UTC), datetime(2050, 7, 11, tzinfo=UTC), "July 2050")),
]
CMEMS_CASES = [
    ("data.cmems.sst", Interval(NOW - timedelta(days=10), NOW - timedelta(days=8), "recent")),
    ("data.cmems.sea_level", Interval(NOW - timedelta(days=10), NOW - timedelta(days=8), "recent")),
    ("data.cmems.chlorophyll", Interval(NOW - timedelta(days=12), NOW - timedelta(days=10), "recent")),
    ("data.cmems.physics_forecast", Interval(NOW, NOW + timedelta(days=2), "next days")),
]


@pytest.mark.parametrize(("cid", "target", "interval"), CASES, ids=[f"{c[0]}-{i}" for i, c in enumerate(CASES)])
async def test_contract(cid, target, interval):
    p = await CONNECTORS[cid].get(target, interval)
    assert p.kind == CONNECTORS[cid].produces
    sizes = [len(v) for v in p.data.values() if isinstance(v, list)]
    assert sizes and max(sizes) > 0, f"{cid} returned no rows"


@pytest.mark.parametrize(("cid", "interval"), CMEMS_CASES, ids=[c[0] for c in CMEMS_CASES])
async def test_cmems_contract(cid, interval, monkeypatch):
    """Needs Copernicus Marine credentials in .env (the test configuration blanks the environment)."""
    from dotenv import dotenv_values

    from icurus.core.config import ROOT, settings

    env = {**dotenv_values(ROOT / ".env"), **dotenv_values(ROOT / "backend" / ".env")}
    user, password = env.get("ICURUS_COPERNICUS_MARINE_USERNAME"), env.get("ICURUS_COPERNICUS_MARINE_PASSWORD")
    if not (user and password):
        pytest.skip("Copernicus Marine credentials are not configured")
    monkeypatch.setattr(settings(), "copernicus_marine_username", user)
    monkeypatch.setattr(settings(), "copernicus_marine_password", password)
    p = await CONNECTORS[cid].get(CHENNAI, interval)
    assert p.kind == CONNECTORS[cid].produces and p.data["times"] and p.data["lats"] and p.data["lons"]
    flat = [v for t in p.data["values"] for row in t for v in (row if not isinstance(row[0], list) else [x for r in row for x in r])]
    assert any(v is not None for v in flat), f"{cid} returned only masked cells"


SKY_CASES = [
    ("data.simbad.resolve", None, {"name": "NGC 1300"}, lambda d: d["coordinates"]["ra_deg"] > 49),
    ("data.gaia.source", {"name": "Barnard's Star", "coordinates": {"ra_deg": 269.452, "dec_deg": 4.6934}}, {"radius_arcsec": 20}, lambda d: d["sources"]),
    ("data.exoplanet_archive", None, {"hostname": "TRAPPIST-1"}, lambda d: d["count"] >= 7),
    ("data.legacysurvey.cutout", {"name": "NGC 1300", "coordinates": {"ra_deg": 49.920813, "dec_deg": -19.411114}}, {}, lambda d: d["footprint"]),
]


@pytest.mark.parametrize(("cid", "target", "params", "check"), SKY_CASES, ids=[c[0] for c in SKY_CASES])
async def test_sky_contract(cid, target, params, check):
    p = await CONNECTORS[cid].get(target, None, params)
    assert p.kind == CONNECTORS[cid].produces and check(p.data)
