"""WP-04: understanding and target resolution (ICU-BE-003 §8.3, §8.4, §17.6, Appendix X-7).

The language model is replaced by recorded replies, so these tests check the plumbing around it:
the strict call, measurand validation, follow-up context, time parsing and every resolver on
recorded HTTP responses. Whether the live model extracts these intents is spike S-1."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from icurus.data.http import set_transport
from icurus.llm.gateway import Gateway
from icurus.llm.scheduler import TokenScheduler
from icurus.llm.scripted import RecordedTransport
from icurus.understand import resolve as R
from icurus.understand.context import remember
from icurus.understand.extract import normalise, understand, user_message
from icurus.understand.nomenclature import rows_from_records
from icurus.understand.schema import ResearchIntent, Target, TimeSpec
from icurus.understand.timeparse import parse
from tests.http_fixtures import Routes

EXAMPLES = json.loads((Path(__file__).parent / "fixtures" / "llm" / "understand_examples.json").read_text())
NOW = datetime(2026, 10, 31, 10, 0, tzinfo=UTC)
MOON = json.loads((Path(__file__).parent / "fixtures" / "http" / "moon_nomenclature.json").read_text())


def gw_for(*keys: str) -> tuple[Gateway, RecordedTransport]:
    tr = RecordedTransport({"ResearchIntent": [{"content": EXAMPLES[k], "tokens_in": 1600, "tokens_out": 400} for k in keys]})

    async def rec(_row):
        pass

    return Gateway(tr, TokenScheduler(8000, 200000, 30, 1000), "openai/gpt-oss-120b", recorder=rec), tr


@pytest.fixture
def routes():
    r = Routes()
    r.add("geocoding-api.open-meteo.com", "/v1/search", "openmeteo_geocode_silchar.json", query={"name": "Silchar"})
    r.add("geocoding-api.open-meteo.com", "/v1/search", "openmeteo_geocode_springfield.json", query={"name": "Springfield"})
    r.add("geocoding-api.open-meteo.com", "/v1/search", query={"name": "Joshimath"}, body='{"results": [{"name": "Joshimath", "latitude": 30.555, "longitude": 79.565, "feature_code": "PPL", "country": "India", "admin1": "Uttarakhand"}]}')
    r.add("geocoding-api.open-meteo.com", "/v1/search", query={"name": "Chennai"}, body='{"results": [{"name": "Chennai", "latitude": 13.0878, "longitude": 80.2785, "feature_code": "PPLA", "country": "India", "admin1": "Tamil Nadu"}]}')
    r.add("geocoding-api.open-meteo.com", "/v1/search", query={"name": "Delhi"}, body='{"results": [{"name": "Delhi", "latitude": 28.6519, "longitude": 77.2315, "feature_code": "PPLA", "country": "India", "admin1": "Delhi"}]}')
    r.add("cds.unistra.fr", "/cgi-bin/nph-sesame/-oxp/SNV", "sesame_ngc1300.xml", content_type="text/xml")
    r.add("services.swpc.noaa.gov", "/json/solar_regions.json", "swpc_solar_regions.json")
    set_transport(r.transport())
    yield r
    set_transport(None)


# expected (frames, asks as (operation, measurand, object), interval start, interval end or None for now)
EXPECTED = {
    "1_silchar": (["earth_geographic"], [("measure", "area", "flood")], "2024-07-01T00:00:00Z", "2024-08-01T00:00:00Z"),
    "2_joshimath": (["earth_geographic"], [("trend", "event_rate", "earthquake"), ("characterise", "b_value", "earthquake")], "2020-01-01T00:00:00Z", None),
    "3_storm": (["global"], [("measure", "kp", "geomagnetic_storm"), ("classify", "storm_scale", "geomagnetic_storm")], "2024-05-10T00:00:00Z", "2024-05-11T00:00:00Z"),
    "4_surya": (["heliographic"], [("forecast", "flare_probability", "solar_flare"), ("classify", "flare_class", "solar_flare")], "2024-05-01T00:00:00Z", "2024-05-11T00:00:00Z"),
    "5_shackleton": (["selenographic"], [("characterise", "crater_density", "crater")], None, None),
    "6_ngc1300": (["sky_icrs"], [("classify", "morphology_fraction", "galaxy")], None, None),
    "7_chennai": (["earth_geographic"], [("compare", "temperature_anomaly", "sea_surface"), ("detect", "event_count", "marine_heatwave")], "2026-10-01T00:00:00Z", None),
    "8_delhi": (["earth_geographic"], [("trend", "temperature", None), ("trend", "event_count", "heatwave")], "1940-01-01T00:00:00Z", None),
}


@pytest.mark.parametrize("key", list(EXPECTED))
async def test_worked_examples(key, routes):
    frames, asks, start, end = EXPECTED[key]
    gw, tr = gw_for(key)
    intent = await understand(EXAMPLES[key]["question"], gw, NOW)
    assert tr.bodies[0]["response_format"]["json_schema"]["name"] == "ResearchIntent"
    assert [t.frame for t in intent.targets] == frames
    assert [(a.operation, a.measurand, a.object) for a in intent.asks] == asks
    iv = parse(intent.time, NOW)
    s, e = iv.iso()
    if start:
        assert s == start
    if end:
        assert e == end
    elif start:
        assert iv.end == NOW
    assert iv.assumptions or intent.time.start
    for t in intent.targets:
        out = await (R.resolve_moon(t, MOON) if t.frame == "selenographic" else R.resolve(t))
        assert isinstance(out, R.Resolved), out


async def test_ambiguous_place_becomes_a_clarify_question(routes):
    gw, _ = gw_for("springfield")
    intent = await understand("How much rain fell in Springfield last month?", gw, NOW)
    out = await R.resolve(intent.targets[0])
    assert isinstance(out, R.Clarify)
    assert out.question == "Which Springfield do you mean?"
    assert [o["label"] for o in out.options] == ["Springfield, Missouri, United States", "Springfield, Illinois, United States", "Springfield, Massachusetts, United States"]
    assert all(o["frame"] == "earth_geographic" and o["geometry"]["type"] == "Polygon" for o in out.options)


async def test_project_regions_win_and_the_gazetteer_comes_before_geocoding(routes):
    region = {"id": "g1", "name": "Joshimath, 5 km buffer", "geometry": {"type": "Polygon", "coordinates": [[[79.5, 30.5], [79.6, 30.5], [79.6, 30.6], [79.5, 30.5]]]}}
    out = await R.resolve(Target(text="Joshimath", frame="earth_geographic", role="subject"), regions=[region])
    assert isinstance(out, R.Resolved) and out.region_id == "g1" and out.source == "Project Region"

    async def places(q):
        return [{"name": "Joshimath", "parent": "Chamoli, Uttarakhand, India", "geometry": region["geometry"], "lat": 30.55, "lon": 79.56}]

    out = await R.resolve(Target(text="Joshimath", frame="earth_geographic", role="subject"), places=places)
    assert out.source == "OpenStreetMap gazetteer" and not any(r.url.host.startswith("geocoding") for r in routes.seen)


def test_measurands_are_validated_and_unknown_ones_become_explanations():
    intent = normalise(ResearchIntent.model_validate(EXAMPLES["explain_aurora"]))
    assert intent.asks[0].operation == "explain"
    assert any("aurora_mechanism" in a for a in intent.assumptions)
    i2 = normalise(ResearchIntent.model_validate(EXAMPLES["7_chennai"]))
    assert i2.asks[0].measurand == "temperature_anomaly"


async def test_follow_up_reuses_targets_and_asks():
    gw, _ = gw_for("3_storm", "followup_2019")
    first = await understand("How strong was the storm on 10 May 2024?", gw, NOW)
    state = remember({"other": 1}, first, [{"name": "Earth", "frame": "global"}], ["f1"])
    assert state["other"] == 1 and state["research"]["findings"] == ["f1"]
    second = await understand("and in 2019?", gw, NOW, thread_state=state)
    assert [t.frame for t in second.targets] == ["global"]
    assert [a.measurand for a in second.asks] == ["kp", "storm_scale"]
    assert parse(second.time, NOW).iso() == ("2019-01-01T00:00:00Z", "2020-01-01T00:00:00Z")
    assert any("Same place" in a for a in second.assumptions)
    # the model saw the Thread context
    assert "last_intent" in user_message("and in 2019?", NOW, "UTC", state, [])


async def test_out_of_scope_is_not_patched_by_context():
    gw, _ = gw_for("3_storm", "refuse_quake")
    first = await understand("q", gw, NOW)
    out = await understand("When will the next earthquake hit Joshimath?", gw, NOW, thread_state=remember(None, first, [], []))
    assert out.kind == "out_of_scope" and out.asks == []


def test_user_message_carries_date_zone_targets_and_measurands():
    m = user_message("Q?", NOW, "Asia/Kolkata", None, [{"name": "Joshimath", "frame": "earth_geographic"}])
    assert "Today: 2026-10-31 (time zone Asia/Kolkata)" in m and "Joshimath (earth_geographic)" in m and "storm_scale" in m


# ---- time ----


@pytest.mark.parametrize(
    ("text", "tz", "start", "end"),
    [
        ("yesterday", "Asia/Kolkata", "2026-10-29T18:30:00Z", "2026-10-30T18:30:00Z"),
        ("last monsoon", "UTC", "2026-07-01T00:00:00Z", "2026-09-16T00:00:00Z"),
        ("last month", "UTC", "2026-09-01T00:00:00Z", "2026-10-01T00:00:00Z"),
        ("between 2016 and 2020", "UTC", "2016-01-01T00:00:00Z", "2021-01-01T00:00:00Z"),
        ("in 2019", "UTC", "2019-01-01T00:00:00Z", "2020-01-01T00:00:00Z"),
        ("late May 2024", "UTC", "2024-05-21T00:00:00Z", "2024-06-01T00:00:00Z"),
    ],
)
def test_relative_dates(text, tz, start, end):
    iv = parse(TimeSpec(text=text, start=None, end=None, relative="historical"), NOW, tz)
    assert iv.iso() == (start, end) and iv.assumptions


def test_now_and_explicit_dates():
    iv = parse(TimeSpec(text="right now", start=None, end=None, relative="now"), NOW)
    assert iv.end == NOW and (iv.end - iv.start).days == 1
    iv = parse(TimeSpec(text="10 to 12 May 2024", start="2024-05-10T00:00Z", end="2024-05-12T00:00Z", relative="historical"), NOW)
    assert iv.iso() == ("2024-05-10T00:00:00Z", "2024-05-12T00:00:00Z") and iv.assumptions == []
    iv = parse(TimeSpec(text="10 May 2024", start="2024-05-10", end="2024-05-10", relative="none"), NOW)
    assert iv.iso() == ("2024-05-10T00:00:00Z", "2024-05-11T00:00:00Z"), "one date is that whole day"
    iv = parse(TimeSpec(text="", start=None, end=None, relative="none"), NOW)
    assert "last 30 days" in iv.assumptions[0]


# ---- resolvers ----


async def test_sky_coordinates_and_names(routes):
    out = await R.resolve(Target(text="RA 202.47, Dec 47.19", frame="sky_icrs", role="subject"))
    assert out.coordinates == {"ra_deg": 202.47, "dec_deg": 47.19}
    out = await R.resolve(Target(text="13h29m52.7s +47d11m43s", frame="sky_icrs", role="subject"))
    assert abs(out.coordinates["ra_deg"] - 202.4696) < 1e-3 and abs(out.coordinates["dec_deg"] - 47.1953) < 1e-3
    out = await R.resolve(Target(text="NGC 1300", frame="sky_icrs", role="subject"))
    assert out.coordinates["object_type"] == "GiG" and abs(out.coordinates["ra_deg"] - 49.92113) < 1e-6
    routes.routes.insert(0, ("cds.unistra.fr", "/cgi-bin/nph-sesame/-oxp/SNV", {}, 200, (Path(__file__).parent / "fixtures/http/sesame_unknown.xml").read_bytes(), "text/xml"))
    assert isinstance(await R.resolve(Target(text="NOTANOBJECT", frame="sky_icrs", role="subject")), R.Unresolved)


async def test_solar_active_regions(routes):
    out = await R.resolve(Target(text="AR 14251", frame="heliographic", role="subject"))
    assert out.name == "AR 14251" and out.coordinates["location"] == "S12E47" and out.coordinates["first_observed"] == "2026-10-29"
    gone = await R.resolve(Target(text="AR 13664", frame="heliographic", role="subject"))
    assert isinstance(gone, R.Unresolved) and "recent days" in gone.reason


async def test_lunar_features():
    out = await R.resolve_moon(Target(text="the floor of Shackleton crater", frame="selenographic", role="subject"), MOON)
    assert out.name == "Shackleton" and out.coordinates["diameter_km"] == 21.0
    assert isinstance(await R.resolve_moon(Target(text="Shackleton", frame="selenographic", role="subject"), []), R.Unresolved)
    rows = rows_from_records([{"clean_name": "Tycho", "center_lat": "-43.31", "center_lon": "348.64", "diameter": "85.29", "type": "Crater, craters"}])
    assert rows == [{"name": "Tycho", "lat": -43.31, "lon": -11.36, "diameter_km": 85.29, "type": "Crater, craters"}]


async def test_stations():
    r = Routes()
    r.add("service.earthscope.org", "/fdsnws/station/1/query", "fdsn_station_iu_anmo.txt", query={"station": "ANMO"}, content_type="text/plain")
    r.add("service.earthscope.org", "/fdsnws/station/1/query", "fdsn_station_near_joshimath.txt", query={"maxradius": "2"}, content_type="text/plain")
    set_transport(r.transport())
    try:
        out = await R.resolve(Target(text="IU.ANMO", frame="station", role="subject"))
        assert out.name == "IU.ANMO" and out.coordinates["latitude"] == 34.945981
        near = await R.resolve(Target(text="near Joshimath", frame="station", role="subject"), near=(30.555, 79.565))
        assert near.name == "IN.TEH" and near.assumptions
    finally:
        set_transport(None)
