"""WP-10a: data connectors on recorded responses (ICU-BE-003 §14): typed products for the sample
targets, the cache, the shared Open-Meteo limit and the daily reference series. Live contract
tests are in test_connectors_live.py (marker "live")."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from icurus.core.storage import store
from icurus.data import base
from icurus.data.base import Limiter, RateLimit, RedisLimiter, set_limiter
from icurus.data.connectors import CONNECTORS
from icurus.data.http import set_transport
from icurus.data.reference import refresh_all
from icurus.db.models import DataCache
from icurus.db.session import maker
from icurus.understand.timeparse import Interval
from tests.http_fixtures import Routes

NOW = datetime(2026, 10, 31, 9, 30, tzinfo=UTC)
JOSHIMATH = {"name": "Joshimath", "frame": "earth_geographic", "geometry": {"type": "Polygon", "coordinates": [[[79.5, 30.5], [79.63, 30.5], [79.63, 30.61], [79.5, 30.61], [79.5, 30.5]]]}}
DELHI = {"name": "Delhi", "frame": "earth_geographic", "coordinates": {"lat": 28.6519, "lon": 77.2315}}
SWPC = "services.swpc.noaa.gov"


def iv(a: str, b: str) -> Interval:
    return Interval(datetime.fromisoformat(a).replace(tzinfo=UTC), datetime.fromisoformat(b).replace(tzinfo=UTC), f"{a} to {b}")


@pytest.fixture
def routes(monkeypatch):
    for prefix in ("cache/data/", "reference/series/"):
        store().delete_prefix(prefix)
    monkeypatch.setattr(base, "now", lambda: NOW)
    set_limiter(Limiter())
    r = Routes()
    r.add(SWPC, "/products/noaa-planetary-k-index.json", "swpc_kp.json")
    r.add(SWPC, "/json/goes/primary/xrays-7-day.json", "swpc_xrays.json")
    r.add(SWPC, "/json/rtsw/rtsw_wind_1m.json", "swpc_rtsw_wind.json")
    r.add(SWPC, "/json/solar_regions.json", "swpc_solar_regions.json")
    r.add(SWPC, "/json/ovation_aurora_latest.json", "swpc_ovation.json")
    r.add(SWPC, "/products/alerts.json", "swpc_alerts.json")
    r.add("kp.gfz-potsdam.de", "/app/files/Kp_ap_since_1932.txt", "gfz_kp.txt", content_type="text/plain")
    r.add("earthquake.usgs.gov", "/fdsnws/event/1/query", "usgs_2020.json", query={"starttime": "2020-01-01T00:00:00"})
    r.add("earthquake.usgs.gov", "/fdsnws/event/1/query", "usgs_2021.json", query={"starttime": "2021-01-01T00:00:00"})
    r.add("service.earthscope.org", "/fdsnws/station/1/query", "fdsn_channels.txt", content_type="text/plain")
    r.add("api.open-meteo.com", "/v1/forecast", "openmeteo_forecast_delhi.json")
    r.add("archive-api.open-meteo.com", "/v1/archive", "openmeteo_archive_delhi.json")
    r.add("gml.noaa.gov", "/webdata/ccgg/trends/co2/co2_mm_mlo.txt", "gml_co2_mm_mlo.txt", content_type="text/plain")
    r.add("data.giss.nasa.gov", "/gistemp/tabledata_v4/GLB.Ts+dSST.csv", "gistemp_glb.csv", content_type="text/csv")
    r.add("www.cpc.ncep.noaa.gov", "/data/indices/oni.ascii.txt", "cpc_oni.txt", content_type="text/plain")
    set_transport(r.transport())
    yield r
    set_transport(None)
    set_limiter(None)


async def test_kp_storm_of_10_may_2024_from_the_archive(routes):
    p = await CONNECTORS["data.swpc.kp"].get(None, iv("2024-05-10T00:00", "2024-05-12T00:00"))
    assert p.kind == "index_series" and p.data["measurand"] == "kp" and p.data["unit"] == "1"
    assert max(p.data["values"]) == 9.0 and p.data["times"][0] == "2024-05-10T00:00:00Z"
    assert p.data["sources"] == ["GFZ Potsdam Kp archive"]
    assert p.licence.startswith("Public domain")


async def test_kp_now_from_swpc(routes):
    p = await CONNECTORS["data.swpc.kp"].get(None, iv("2026-10-30T09:30", "2026-10-31T09:30"))
    assert p.data["sources"] == ["NOAA SWPC real time"] and len(p.data["values"]) == 8 and all(t.endswith("Z") for t in p.data["times"])


async def test_space_weather_realtime_products(routes):
    window = iv("2026-10-31T08:00", "2026-10-31T09:30")
    x = await CONNECTORS["data.swpc.goes_xray"].get(None, window)
    assert x.kind == "flux_timeseries" and x.data["unit"] == "W/m^2" and len(x.data["values"]) == 6 and x.data["energy"] == "0.1-0.8nm"
    w = await CONNECTORS["data.swpc.solar_wind"].get(None, window)
    assert w.data["variables"]["speed"]["unit"] == "km/s" and w.data["variables"]["speed"]["values"] == [410.0, 411.0, 412.0, 413.0, 414.0]
    assert w.data["spacecraft"] == ["DSCOVR"]  # the inactive spacecraft's rows are dropped
    reg = await CONNECTORS["data.swpc.solar_regions"].get(None, window)
    assert {o["region"] for o in reg.data["objects"]} == {4251, 4252}
    a = await CONNECTORS["data.swpc.aurora"].get(None, None)
    assert a.data["unit"] == "percent" and a.data["points"][2] == [10.0, 67.0, 22.0]
    al = await CONNECTORS["data.swpc.alerts"].get(None, iv("2026-10-30T00:00", "2026-10-31T09:30"))
    assert [r["product_id"] for r in al.data["records"]] == ["K04A"]
    with pytest.raises(Exception, match="last 7 days"):
        await CONNECTORS["data.swpc.goes_xray"].get(None, iv("2024-05-01T00:00", "2024-05-11T00:00"))


async def test_usgs_catalogue_is_split_by_year(routes):
    p = await CONNECTORS["data.usgs.catalogue"].get(JOSHIMATH, iv("2020-01-01T00:00", "2022-01-01T00:00"))
    assert p.kind == "event_catalogue" and [e["id"] for e in p.data["events"]] == ["us1", "us2", "us3"]
    assert p.data["events"][0]["magnitude"] == 4.1 and p.data["query"]["maxradiuskm"] == 100
    assert sum(r.url.host == "earthquake.usgs.gov" for r in routes.seen) == 2
    assert CONNECTORS["data.usgs.catalogue"].ttl(iv("2020-01-01T00:00", "2022-01-01T00:00"), {}) == 2592000


async def test_fdsn_stations(routes):
    p = await CONNECTORS["data.fdsn.stations"].get(JOSHIMATH, iv("2024-01-01T00:00", "2024-02-01T00:00"))
    assert p.data["stations"] == [{"network": "IN", "station": "TEH", "lat": 30.39, "lon": 78.48, "elevation_m": 1700.0, "channels": ["HHZ", "HHN", "HHE"], "sample_rates": [100.0, 100.0, 100.0]}]


async def test_open_meteo_forecast_and_archive(routes):
    f = await CONNECTORS["data.openmeteo.forecast"].get(DELHI, None)
    assert f.kind == "point_timeseries" and f.data["variables"]["temperature_2m"] == {"values": [21.4, 20.9], "unit": "degC"}
    assert f.data["times"][0] == "2026-10-31T00:00Z"
    a = await CONNECTORS["data.openmeteo.archive"].get(DELHI, iv("1991-01-01T00:00", "2026-01-01T00:00"))
    assert a.data["variables"]["precipitation_sum"]["unit"] == "mm" and a.data["cadence"] == "1d"
    q = next(r for r in routes.seen if r.url.host.startswith("archive")).url.params
    assert q["start_date"] == "1991-01-01" and q["end_date"] == "2025-12-31" and q["wind_speed_unit"] == "ms"


async def test_climate_series(routes):
    co2 = await CONNECTORS["data.gml.co2"].get(None, iv("2015-01-01T00:00", "2026-01-01T00:00"))
    assert co2.data["values"] == [399.98, 400.28, 427.1] and co2.data["uncertainty"][0] == 0.2 and co2.data["site"] == "Mauna Loa"
    g = await CONNECTORS["data.gistemp.global"].get(None, iv("2024-01-01T00:00", "2025-01-01T00:00"))
    assert len(g.data["values"]) == 12 and g.data["annual"]["2024"] == 1.28 and g.data["unit"] == "delta_degC"
    o = await CONNECTORS["data.cpc.oni"].get(None, None)
    assert o.data["times"] == ["2023-01-01T00:00:00Z", "2023-02-01T00:00:00Z", "2024-12-01T00:00:00Z"] and o.data["values"][-1] == 0.18


async def test_a_second_call_within_ttl_comes_from_the_cache(routes):
    w = iv("2026-10-30T09:30", "2026-10-31T09:30")
    first = await CONNECTORS["data.swpc.kp"].get(None, w)
    second = await CONNECTORS["data.swpc.kp"].get(None, w)
    assert not first.from_cache and second.from_cache and second.data == first.data
    assert sum(r.url.path == "/products/noaa-planetary-k-index.json" for r in routes.seen) == 1
    async with maker()() as db:
        row = await db.get(DataCache, first.cache_key)
    assert row is not None and row.source == "data.swpc.kp" and row.bytes > 0 and row.expires_at is not None


async def test_open_meteo_limit_serves_cached_data_with_a_warning(routes, monkeypatch):
    from icurus.data.openmeteo import _OpenMeteo

    c = CONNECTORS["data.openmeteo.forecast"]
    monkeypatch.setattr(_OpenMeteo, "rate", RateLimit(per_minute=1))
    monkeypatch.setattr(c, "ttl", lambda iv, params: -1)  # already stale once written
    first = await c.get(DELHI, None)
    second = await c.get(DELHI, None)
    assert second.from_cache and second.data == first.data
    assert any("request limit" in w for w in second.warnings)
    # every Open-Meteo connector shares the counter
    with pytest.raises(Exception, match="request limit"):
        await CONNECTORS["data.openmeteo.archive"].get(DELHI, iv("1991-01-01T00:00", "1992-01-01T00:00"))


async def test_reference_series_refresh_daily_and_fall_back_to_the_stored_copy(routes):
    out = await refresh_all()
    # the global CO2 file has no fixture: one failing source does not stop the others
    assert out.pop("reference.gml_co2_global").startswith("failed")
    assert out == {"reference.gfz_kp": "ok", "reference.gml_co2_mlo": "ok", "reference.gistemp_global": "ok", "reference.cpc_oni": "ok"}
    set_transport(Routes().transport())  # every source down
    from icurus.data.climate import Gistemp

    s = await Gistemp().load()  # fresh copy: no network needed
    assert s["annual"]["2023"] == 1.17


async def test_redis_limiter_shares_the_count():
    class R:
        def __init__(self):
            self.d = {}

        async def get(self, k):
            return self.d.get(k)

        async def incr(self, k):
            self.d[k] = int(self.d.get(k, 0)) + 1

        async def expire(self, k, s):
            pass

    r = R()
    a, b = RedisLimiter(r, clock=lambda: 1000), RedisLimiter(r, clock=lambda: 1000)
    lim = RateLimit(per_minute=2)
    assert await a.allow("openmeteo", lim) and await b.allow("openmeteo", lim)
    assert not await a.allow("openmeteo", lim)


def test_every_connector_matches_its_capability():
    from icurus.capabilities.registry import registry
    from icurus.capabilities.seed import AWAITING_LIVE_CHECK

    for cid, c in CONNECTORS.items():
        d = registry().by_id(cid)
        assert d is not None and c.produces in d.produced_kinds(), cid
        assert d.status == ("planned" if cid in AWAITING_LIVE_CHECK else "implemented"), cid


async def test_connector_rows_are_indexed(routes):
    await CONNECTORS["data.cpc.oni"].get(None, None)
    async with maker()() as db:
        rows = (await db.scalars(select(DataCache).where(DataCache.source == "data.cpc.oni"))).all()
    assert rows
