"""WP-06: capability analysis and selection (ICU-BE-003 §8.5 to §8.10): backward search, hard
filters with reasons, scoring with the Table 16 weights, the model's choice among offered chains,
and the stored trace. Reproducible from the intent, the registry and worker health."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from icurus.capabilities.descriptor import CapabilityDescriptor
from icurus.capabilities.registry import Registry, registry
from icurus.capabilities.select import Context, availability, select, store_trace
from icurus.conversation.modes import mode
from icurus.db.models import Answer, SelectionTrace, Thread
from icurus.db.session import maker
from icurus.llm.gateway import Gateway
from icurus.llm.scheduler import TokenScheduler
from icurus.llm.scripted import RecordedTransport
from icurus.understand.extract import normalise
from icurus.understand.schema import ResearchIntent
from icurus.understand.timeparse import parse
from tests.helpers import signup

EX = json.loads((Path(__file__).parent / "fixtures" / "llm" / "understand_examples.json").read_text())
NOW = datetime(2026, 10, 31, tzinfo=UTC)


def setup(key: str, area: float = 50, health=None):
    intent = normalise(ResearchIntent.model_validate(EX[key]))
    frame = intent.targets[0].frame if intent.targets else "global"
    return intent, [Context(frame, parse(intent.time, NOW), area, health or {}, now=NOW) for _ in intent.asks]


def gw(choice_replies):
    async def rec(_):
        pass

    tr = RecordedTransport({"ChoiceSet": [{"content": r} for r in choice_replies]})
    return Gateway(tr, TokenScheduler(8000, 200000, 30, 1000), "openai/gpt-oss-120b", recorder=rec), tr


async def test_storm_selects_kp_and_scales_on_kp():
    intent, ctx = setup("3_storm")
    s = await select(intent, mode("base"), registry(), ctx)
    assert s.choice[0].root.signature() == "data.swpc.kp"
    assert s.choice[1].root.signature() == "algo.noaa_scales(data.swpc.kp)"
    assert not s.llm_used


async def test_seismicity_chains():
    intent, ctx = setup("2_joshimath")
    s = await select(intent, mode("base"), registry(), ctx)
    assert [c.root.signature() for c in s.choice.values()] == ["algo.event_rate_trend(data.usgs.catalogue)", "algo.gr_bvalue(data.usgs.catalogue)"]


async def test_unavailable_asks_say_which_filter_removed_each_chain():
    intent, ctx = setup("6_ngc1300")
    s = await select(intent, mode("base"), registry(), ctx)
    assert s.choice == {}
    assert any(c.rejected_by == "status" and c.reason == "data.gzdesi.lookup is planned" for c in s.rejected)
    # the Chennai sea example (worked example 7): Copernicus Marine SST against its baseline (WP-10b);
    # air temperature is not the sea surface
    intent, ctx = setup("7_chennai")
    s = await select(intent, mode("base"), registry(), ctx)
    assert s.choice[0].root.signature() == "algo.anomaly(data.cmems.sst)"
    assert "object" in {c.rejected_by for c in s.rejected}


async def test_real_time_products_are_not_offered_for_old_dates():
    intent, ctx = setup("4_surya")
    s = await select(intent, mode("base"), registry(), ctx)
    assert any(c.rejected_by == "coverage_dates" and "last 7 days" in c.reason for c in s.rejected)


async def test_selection_is_reproducible():
    a = await select(*setup("8_delhi")[:1], mode("mild"), registry(), setup("8_delhi")[1])
    b = await select(*setup("8_delhi")[:1], mode("mild"), registry(), setup("8_delhi")[1])
    assert a.trace() == b.trace()
    assert all(len(cs) <= 3 for cs in a.shortlist.values())


async def test_scores_use_the_mode_weights():
    intent, ctx = setup("3_storm")
    base = await select(intent, mode("base"), registry(), ctx)
    deep = await select(intent, mode("deep"), registry(), setup("3_storm")[1])
    c = base.choice[0]
    w = mode("base").weights
    expect = w["wf"] * c.scores["F"] + w["wq"] * c.scores["Q"] + w["wa"] * c.scores["A"] - w["wt"] * c.scores["T"] - w["wk"] * c.scores["K"] - w["wu"] * c.scores["U"]
    assert c.total == pytest.approx(expect, abs=1e-3)
    assert deep.choice[0].total != c.total
    assert mode("base").k == 3 and mode("deep").k == 5


async def test_base_tie_lets_the_model_choose_only_among_offered_chains():
    intent, ctx = setup("8_delhi")
    first = await select(intent, mode("base"), registry(), ctx)
    trend = first.shortlist[0]
    assert len(trend) >= 2 and trend[0].total - trend[1].total < 0.05  # Mann-Kendall and Sen tie
    reply = {"choices": [{"ask_index": 0, "chain_id": trend[1].id, "reason": "Gives the warming rate per decade"}], "extra_context": [], "decline": None}
    g, tr = gw([reply])
    s = await select(intent, mode("base"), registry(), setup("8_delhi")[1], gateway=g)
    assert s.llm_used and s.choice[0].id == trend[1].id and s.reasons[trend[1].id] == "Gives the warming rate per decade"
    enum = tr.bodies[0]["response_format"]["json_schema"]["schema"]["$defs"]["Choice"]["properties"]["chain_id"]["enum"]
    assert enum == [c.id for cs in s.shortlist.values() for c in cs]
    assert "Ask 0: trend temperature" in tr.bodies[0]["messages"][1]["content"]


async def test_mild_keeps_at_most_one_context_chain():
    intent, ctx = setup("2_joshimath")
    first = await select(intent, mode("mild"), registry(), ctx)
    ids = [c.id for cs in first.shortlist.values() for c in cs]
    reply = {"choices": [{"ask_index": 0, "chain_id": first.shortlist[0][0].id, "reason": "rate"}, {"ask_index": 1, "chain_id": first.shortlist[1][0].id, "reason": "b"}], "extra_context": [{"ask_index": 0, "chain_id": i, "reason": "context"} for i in ids[1:3]], "decline": None}
    g, _ = gw([reply])
    s = await select(intent, mode("mild"), registry(), setup("2_joshimath")[1], gateway=g)
    assert len(s.context_chains) <= 1


def _custom(status: str, worker: str = "terra", fallback=None) -> Registry:
    base = [d for d in registry() if d.id in ("data.pc.sentinel2",)]
    m = CapabilityDescriptor(id="model.test.flood", kind="model", operation="segment", title="Flood", summary="x", consumes=[{"kind": "optical_image_stack"}], produces=[{"kind": "raster_mask"}], measurands=["area"], objects=["flood"], frames=["earth_geographic"], latency_s={"p50": 30, "p95": 60}, host={"worker": worker, "fallback": fallback}, provenance_tag="model_prediction", status=status, licence="Apache-2.0")
    return Registry([*base, m])


async def test_experimental_capabilities_only_in_deep():
    intent = ResearchIntent.model_validate({**EX["1_silchar"], "asks": [{"operation": "segment", "measurand": "area", "object": "flood", "sub_question": None}]})
    ctx = [Context("earth_geographic", parse(intent.time, NOW), 50, {"terra": "online"}, now=NOW)]
    base = await select(intent, mode("base"), _custom("experimental"), ctx)
    assert base.choice == {} and base.rejected[0].rejected_by == "status"
    deep = await select(intent, mode("deep"), _custom("experimental"), [Context("earth_geographic", parse(intent.time, NOW), 50, {"terra": "online"}, now=NOW)])
    assert deep.choice[0].root.signature() == "model.test.flood(data.pc.sentinel2)"
    assert deep.choice[0].scores["U"] == 0.0  # Sentinel-2 is an observation in the chain


async def test_availability_and_area():
    intent = ResearchIntent.model_validate({**EX["1_silchar"], "asks": [{"operation": "segment", "measurand": "area", "object": "flood", "sub_question": None}]})
    for health, fallback, a in (({"terra": "online"}, None, 1.0), ({"terra": "offline"}, "backend", 0.5), ({}, None, 0.0)):
        s = await select(intent, mode("base"), _custom("implemented", fallback=fallback), [Context("earth_geographic", parse(intent.time, NOW), 50, health, now=NOW)])
        assert availability(s.choice[0], health) == a
    big = await select(intent, mode("base"), registry(), [Context("earth_geographic", parse(intent.time, NOW), 5000, now=NOW)])
    assert any(c.rejected_by == "max_area" for c in big.rejected)


async def test_explanations_and_refusals_select_nothing():
    for key in ("explain_aurora", "refuse_quake"):
        intent, _ = setup(key)
        s = await select(intent, mode("base"), registry(), [])
        assert s.choice == {} and s.trace()["candidates"] == []


async def test_every_answer_stores_a_trace(client):
    me = await signup(client)
    pid = (await client.post("/projects", json={"name": "Trace"})).json()["id"]
    intent, ctx = setup("2_joshimath")
    s = await select(intent, mode("base"), registry(), ctx)
    async with maker()() as db:
        th = Thread(project_id=pid, owner_id=me["id"])
        db.add(th)
        await db.flush()
        an = Answer(project_id=pid, thread_id=th.id, mode="base", status="planning")
        db.add(an)
        await db.flush()
        tid = await store_trace(db, an.id, s)
        await db.commit()
        row = await db.get(SelectionTrace, tid)
    assert row.choice["chosen"]["0"]["chain"] == "algo.event_rate_trend(data.usgs.catalogue)"
    assert {c["chain"] for c in row.candidates} >= {"algo.gr_bvalue(data.usgs.catalogue)"}
    assert all({"F", "Q", "A", "T", "K", "U"} == set(c["scores"]) for c in row.candidates)
    assert row.rejected and all(r["filter"] for r in row.rejected)
