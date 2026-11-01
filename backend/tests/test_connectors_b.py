"""WP-10b: the remaining Open-Meteo connectors and Copernicus Marine (ICU-BE-003 p. 47), on
recorded responses and a stand-in for the Copernicus Marine SDK. Live contract tests are in
test_connectors_live.py (marker "live")."""

import numpy as np
import pytest

from icurus.core.config import settings
from icurus.core.storage import store
from icurus.data import base, cmems
from icurus.data.base import Limiter, set_limiter
from icurus.data.connectors import CONNECTORS
from icurus.data.http import set_transport
from icurus.engine.errors import EngineError
from tests.http_fixtures import Routes
from tests.test_connectors import DELHI, NOW, iv

CHENNAI = {"name": "Chennai coast", "frame": "earth_geographic", "coordinates": {"lat": 13.08, "lon": 80.4}}
SILCHAR = {"name": "Silchar", "frame": "earth_geographic", "coordinates": {"lat": 24.83, "lon": 92.78}}


@pytest.fixture
def routes(monkeypatch):
    store().delete_prefix("cache/data/")
    monkeypatch.setattr(base, "now", lambda: NOW)
    set_limiter(Limiter())
    r = Routes()
    r.add("marine-api.open-meteo.com", "/v1/marine", "openmeteo_marine_chennai.json")
    r.add("air-quality-api.open-meteo.com", "/v1/air-quality", "openmeteo_air_delhi.json")
    r.add("flood-api.open-meteo.com", "/v1/flood", "openmeteo_flood_silchar.json")
    r.add("climate-api.open-meteo.com", "/v1/climate", "openmeteo_climate_delhi.json")
    set_transport(r.transport())
    yield r
    set_transport(None)


async def test_marine_air_flood_and_climate(routes):
    m = await CONNECTORS["data.openmeteo.marine"].get(CHENNAI, None)
    assert m.kind == "point_timeseries" and m.data["variables"]["wave_height"]["unit"] == "m" and len(m.data["times"]) == 24
    a = await CONNECTORS["data.openmeteo.air_quality"].get(DELHI, None)
    assert a.data["variables"]["pm2_5"]["unit"] == "ug/m^3" and "CAMS" in a.attribution
    f = await CONNECTORS["data.openmeteo.flood"].get(SILCHAR, None)
    assert f.data["cadence"] == "1d" and f.data["variables"]["river_discharge"]["values"][0] == 1500.0
    c = await CONNECTORS["data.openmeteo.climate"].get(DELHI, iv("2050-07-01T00:00", "2050-07-11T00:00"))
    assert c.data["model"] and len(c.data["times"]) == 10
    with pytest.raises(EngineError):
        await CONNECTORS["data.openmeteo.climate"].get(DELHI, None)
    # the four share the Open-Meteo request budget
    assert {CONNECTORS[k].rate_group for k in ("data.openmeteo.marine", "data.openmeteo.flood", "data.openmeteo.forecast")} == {"openmeteo"}


def fake_sst(**kw):
    import xarray as xr

    times = np.array(["2026-10-20", "2026-10-21"], dtype="datetime64[ns]")
    lats = np.array([12.5, 13.0, 13.5])
    lons = np.array([80.0, 80.5])
    vals = np.full((2, 3, 2), 302.65)
    vals[0, 0, 0] = np.nan  # a land cell
    fake_sst.calls.append(kw)
    return xr.Dataset({"analysed_sst": (("time", "latitude", "longitude"), vals, {"units": "kelvin"})}, coords={"time": times, "latitude": lats, "longitude": lons})


fake_sst.calls = []


async def test_cmems_sst_on_a_box_around_the_target(monkeypatch):
    store().delete_prefix("cache/data/")
    monkeypatch.setattr(base, "now", lambda: NOW)
    set_limiter(Limiter())
    monkeypatch.setattr(cmems, "open_dataset", fake_sst)
    monkeypatch.setattr(settings(), "copernicus_marine_username", "u")
    monkeypatch.setattr(settings(), "copernicus_marine_password", "p")
    p = await CONNECTORS["data.cmems.sst"].get(CHENNAI, iv("2026-10-20T00:00", "2026-10-22T00:00"))
    assert p.kind == "gridded_field_3d" and p.data["unit"] == "degC" and p.data["values"][0][0][0] is None
    assert p.data["values"][1][2][1] == pytest.approx(29.5) and p.data["times"] == ["2026-10-20T00:00:00Z", "2026-10-21T00:00:00Z"]
    kw = fake_sst.calls[-1]
    assert kw["minimum_longitude"] == pytest.approx(79.4) and kw["maximum_latitude"] == pytest.approx(14.08) and kw["variables"] == ["analysed_sst"]
    assert kw["start_datetime"] == "2026-10-20T00:00:00" and kw["end_datetime"] == "2026-10-21T23:59:59"
    again = await CONNECTORS["data.cmems.sst"].get(CHENNAI, iv("2026-10-20T00:00", "2026-10-22T00:00"))
    assert again.data == p.data and len(fake_sst.calls) == 1  # from the cache


async def test_cmems_without_credentials_is_unavailable(monkeypatch):
    store().delete_prefix("cache/data/")
    set_limiter(Limiter())
    monkeypatch.setattr(settings(), "copernicus_marine_username", "")
    with pytest.raises(EngineError) as e:
        await CONNECTORS["data.cmems.sea_level"].get(CHENNAI, iv("2026-10-20T00:00", "2026-10-22T00:00"))
    assert e.value.code == "credentials_missing"
    assert CONNECTORS["data.cmems.physics_forecast"].produces == "gridded_field_4d"



# ---------- astronomy and the Moon (WP-10b part 2) ----------

NGC1300 = {"name": "NGC 1300", "frame": "sky_icrs", "coordinates": {"ra_deg": 49.920813, "dec_deg": -19.411114}}
BARNARD = {"name": "Barnard's Star", "frame": "sky_icrs", "coordinates": {"ra_deg": 269.4485, "dec_deg": 4.7397}}


@pytest.fixture
def sky(monkeypatch):
    store().delete_prefix("cache/data/")
    store().delete_prefix("cache/cutouts/")
    monkeypatch.setattr(base, "now", lambda: NOW)
    set_limiter(Limiter())
    r = Routes()
    r.add("cds.unistra.fr", "/cgi-bin/nph-sesame/-oxp/SNV", "sesame_ngc1300.xml", content_type="text/xml")
    r.add("gea.esac.esa.int", "/tap-server/tap/sync", "gaia_barnard.json")
    r.add("exoplanetarchive.ipac.caltech.edu", "/TAP/sync", "exoplanet_trappist1.json")
    r.add("www.legacysurvey.org", "/viewer/cutout.jpg", "legacysurvey_blank.jpg", query={"ra": "0.0"}, content_type="image/jpeg")
    r.add("www.legacysurvey.org", "/viewer/cutout.jpg", "legacysurvey_ngc1300.jpg", content_type="image/jpeg")
    set_transport(r.transport())
    yield r
    set_transport(None)


async def test_simbad_gaia_and_exoplanets(sky):
    t = await CONNECTORS["data.simbad.resolve"].get(None, None, {"name": "NGC 1300"})
    assert t.data["frame"] == "sky_icrs" and t.data["coordinates"]["ra_deg"] == pytest.approx(49.92, abs=0.01)
    g = await CONNECTORS["data.gaia.source"].get(BARNARD, None)
    first = g.data["sources"][0]
    assert first["source_id"] == "4472832130942575872" and first["parallax"] == pytest.approx(546.98, abs=0.01) and first["separation_arcsec"] < 0.1
    q = sky.seen[-1].url.params["QUERY"]
    assert "gaiadr3.gaia_source" in q and "CIRCLE(269.4485, 4.7397" in q
    e = await CONNECTORS["data.exoplanet_archive"].get(None, None, {"hostname": "TRAPPIST-1"})
    assert e.data["count"] == 2 and e.data["units"]["pl_rade"] == "R_earth"
    assert "hostname = 'TRAPPIST-1'" in sky.seen[-1].url.params["query"]


async def test_legacy_survey_cutout(sky):
    c = await CONNECTORS["data.legacysurvey.cutout"].get(NGC1300, None)
    assert c.data["footprint"] and store().get_bytes(c.data["image_key"])[:3] == b"\xff\xd8\xff"
    assert c.data["pixscale_arcsec"] == 0.262 and sky.seen[-1].url.params["layer"] == "ls-dr10"
    outside = await CONNECTORS["data.legacysurvey.cutout"].get({"name": "x", "coordinates": {"ra_deg": 0.0, "dec_deg": 80.0}}, None)
    assert not outside.data["footprint"]
    with pytest.raises(EngineError):
        await CONNECTORS["data.legacysurvey.cutout"].get({"name": "Delhi", "coordinates": {"lat": 1, "lon": 2}}, None)


async def test_gzdesi_and_robbins_from_reference_tables(monkeypatch):
    import io

    import pyarrow as pa
    import pyarrow.parquet as pq

    from icurus.data.astro import GZDESI_KEY
    from icurus.data.planetary import ROBBINS_KEY

    store().delete_prefix("cache/data/")
    set_limiter(Limiter())

    def put(key, table):
        b = io.BytesIO()
        pq.write_table(table, b)
        store().put_bytes(key, b.getvalue())

    put(GZDESI_KEY, pa.table({"dr8_id": ["a", "b"], "ra": [49.9208, 49.95], "dec": [-19.4111, -19.40], "smooth-or-featured_featured-or-disk_fraction": [0.91, 0.2], "bar_strong_fraction": [0.78, 0.0]}))
    m = await CONNECTORS["data.gzdesi.lookup"].get(NGC1300, None)
    assert m.data["id"] == "a" and m.data["fractions"]["bar_strong"] == 0.78 and m.data["separation_arcsec"] < 1
    with pytest.raises(EngineError):
        await CONNECTORS["data.gzdesi.lookup"].get({"name": "y", "coordinates": {"ra_deg": 10.0, "dec_deg": 10.0}}, None)
    # around Shackleton at the south pole: three craters within 30 km, one 140 km away, one too small
    put(ROBBINS_KEY, pa.table({"id": ["1", "2", "3", "4", "5"], "lat": [-89.6, -89.5, -89.4, -85.0, -89.6], "lon": [130.0, 200.0, 10.0, 0.0, 129.0], "diameter_km": [3.0, 1.5, 2.2, 5.0, 0.5]}))
    shack = {"name": "Shackleton", "frame": "selenographic", "coordinates": {"latitude": -89.67, "longitude": 129.78, "diameter_km": 21.0}}
    r = await CONNECTORS["data.robbins.craters"].get(shack, None, {"radius_km": 30})
    assert r.data["count"] == 3 and {o["id"] for o in r.data["objects"]} == {"1", "2", "3"} and r.data["area_km2"] == pytest.approx(2827, rel=0.01)
    store().delete_prefix("reference/robbins/")
    store().delete_prefix("cache/data/")
    with pytest.raises(EngineError) as e:
        await CONNECTORS["data.robbins.craters"].get(shack, None)
    assert "icurus-seed-robbins" in e.value.message


async def test_iau_nomenclature(monkeypatch):
    from pathlib import Path

    from icurus.understand.resolve import NOMENCLATURE_KEY

    store().delete_prefix("cache/data/")
    set_limiter(Limiter())
    store().put_bytes(NOMENCLATURE_KEY, (Path(__file__).parent / "fixtures/http/moon_nomenclature.json").read_bytes())
    t = await CONNECTORS["data.iau.nomenclature"].get(None, None, {"name": "Shackleton crater"})
    assert t.data["name"] == "Shackleton" and t.data["coordinates"]["latitude"] < -89
