"""WP-07: Base and Mild end to end through the conversation service (ICU-BE-003 §9), with the
language model replaced by recorded replies and the data sources by recorded responses. Budgets
are enforced and written to the answer; Base asks before a slow model; Deep stops at the Plan
sheet; the hard time limit keeps partial findings; daily quotas apply."""

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import select as sql_select

from icurus.capabilities.descriptor import CapabilityDescriptor
from icurus.capabilities.registry import Registry, registry
from icurus.conversation import service
from icurus.conversation.modes import mode as real_mode
from icurus.conversation.service import AskRequest, Deps, answer
from icurus.core.config import settings
from icurus.db.models import Answer, Intent, LlmCall, SelectionTrace, Thread
from icurus.db.models import Finding as FindingRow
from icurus.db.session import maker
from icurus.engine.errors import EngineError
from icurus.findings.lint import lint_document
from icurus.findings.model import Finding
from icurus.llm.budget import BudgetedGateway
from icurus.llm.gateway import Gateway
from icurus.llm.scheduler import TokenScheduler
from icurus.llm.scripted import RecordedTransport
from tests.helpers import signup

EX = json.loads((Path(__file__).parent / "fixtures" / "llm" / "understand_examples.json").read_text())
NOW = datetime(2026, 10, 31, 9, 30, tzinfo=UTC)


def gateway(intents: list[dict], choices: list[dict] | None = None) -> Gateway:
    async def rec(_):
        pass

    tr = RecordedTransport({"ResearchIntent": [{"content": i, "tokens_in": 1600, "tokens_out": 400} for i in intents], "ChoiceSet": [{"content": c, "tokens_in": 1400, "tokens_out": 200} for c in (choices or [])]})
    return Gateway(tr, TokenScheduler(8000, 200000, 30, 1000), "openai/gpt-oss-120b", recorder=rec)


async def thread_for(client, name="Ananya Sharma"):
    me = await signup(client, name)
    pid = (await client.post("/projects", json={"name": "Research"})).json()["id"]
    async with maker()() as db:
        th = Thread(project_id=pid, owner_id=me["id"], title="Q")
        db.add(th)
        await db.commit()
        return me["id"], pid, th.id


def deps(gw, **kw):
    posted = []

    async def post(req, kind, text, data):
        posted.append({"kind": kind, "text": text, **data})

    return Deps(gateway=gw, now=lambda: NOW, post_message=post, **kw), posted


async def test_base_answer_end_to_end(client, world):
    uid, pid, tid = await thread_for(client)
    d, posted = deps(gateway([EX["3_storm"]]))
    res = await answer(AskRequest(pid, tid, uid, EX["3_storm"]["question"]), d)
    assert res.status == "complete"
    # a Base tie asks the model; with no reply recorded the top-scored chains stand (N-04)
    assert all("highest score" in r for r in res.selection.reasons.values())
    titles = {f.title: f for f in res.findings}
    assert titles["Peak value of kp"].display.value == "9.00" and titles["NOAA scale"].display.value == "G5"
    assert titles["NOAA scale"].display.words == "extreme"
    doc = res.document
    assert doc["headline"] and [b["type"] for b in doc["blocks"]][:2] == ["kpi_row", "paragraph"]
    assert any(b["type"] == "method_note" and "Planetary Kp index" in b["text"] for b in doc["blocks"])
    assert lint_document(doc, res.findings) == []
    b = doc["budget"]
    assert b["llm_calls"] <= 3 and b["llm_tokens_estimate"] <= 6000 and b["wall_s"] <= 45 and b["chains"] == 2
    assert posted[-1]["kind"] == "answer" and posted[-1]["answer_id"] == res.answer_id
    async with maker()() as db:
        a = await db.get(Answer, res.answer_id)
        assert a.status == "complete" and a.document["trace_ref"]
        assert await db.scalar(sql_select(Intent).where(Intent.answer_id == a.id))
        assert await db.scalar(sql_select(SelectionTrace).where(SelectionTrace.answer_id == a.id))
        rows = (await db.scalars(sql_select(FindingRow).where(FindingRow.answer_id == a.id))).all()
        assert {Finding.from_row(r).id for r in rows} >= {f.id for f in res.findings}
        th = await db.get(Thread, tid)
        assert th.state["research"]["findings"] and th.state["research"]["intent"]["asks"][0]["measurand"] == "kp"


async def test_mild_answer_has_context_and_headings(client, world):
    uid, pid, tid = await thread_for(client)
    intent = EX["2_joshimath"]
    from icurus.capabilities.select import Context, select
    from icurus.understand.extract import normalise
    from icurus.understand.schema import ResearchIntent
    from icurus.understand.timeparse import parse

    i = normalise(ResearchIntent.model_validate(intent))
    probe = await select(i, real_mode("mild"), registry(), [Context("earth_geographic", parse(i.time, NOW), 1, now=NOW) for _ in i.asks])
    c0, c1 = probe.shortlist[0][0], probe.shortlist[1][0]
    others = [c for cs in probe.shortlist.values() for c in cs if c not in (c0, c1)]
    choice = {"choices": [{"ask_index": 0, "chain_id": c0.id, "reason": "Monthly counts from the USGS catalogue"}, {"ask_index": 1, "chain_id": c1.id, "reason": "b-value from the same catalogue"}], "extra_context": [{"ask_index": 0, "chain_id": others[0].id, "reason": "Context"}] if others else [], "decline": None}
    d, _ = deps(gateway([intent], [choice]))
    res = await answer(AskRequest(pid, tid, uid, intent["question"], mode="mild"), d)
    assert res.status == "complete" and res.selection.llm_used
    heads = [b["text"] for b in res.document["blocks"] if b["type"] == "heading"]
    assert heads[0] == "Answer" and "How we know" in heads
    assert len(res.selection.context_chains) <= 1
    assert res.document["budget"]["llm_calls"] <= 5 and res.document["budget"]["llm_token_ceiling"] == 12000


def _slow_registry() -> Registry:
    base_caps = [d for d in registry() if d.id == "data.pc.sentinel2"]
    model = CapabilityDescriptor(id="model.prithvi.flood_segmentation", kind="model", operation="segment", title="flood model", summary="x", consumes=[{"kind": "optical_image_stack"}], produces=[{"kind": "raster_mask"}], measurands=["area"], objects=["flood"], frames=["earth_geographic"], latency_s={"p50": 60, "p95": 120}, host={"worker": "terra"}, provenance_tag="model_prediction", status="implemented", licence="Apache-2.0")
    return Registry([*base_caps, model])


async def test_base_asks_before_a_slow_model(client, world):
    uid, pid, tid = await thread_for(client)
    intent = {**EX["2_joshimath"], "question": "How much flooded near Joshimath?", "asks": [{"operation": "segment", "measurand": "area", "object": "flood", "sub_question": None}]}
    d, posted = deps(gateway([intent]), registry=_slow_registry(), health={"terra": "online"})
    res = await answer(AskRequest(pid, tid, uid, intent["question"]), d)
    assert res.status == "waiting_review"
    assert posted[-1]["kind"] == "clarify" and posted[-1]["question"] == "This needs the flood model (about 2 minutes). Run it?"
    assert [o["value"] for o in posted[-1]["options"]] == ["run", "cancel"]


async def test_deep_stops_at_the_plan_sheet(client, world):
    uid, pid, tid = await thread_for(client)
    intent = EX["2_joshimath"]
    from icurus.capabilities.select import Context, select
    from icurus.understand.extract import normalise
    from icurus.understand.schema import ResearchIntent
    from icurus.understand.timeparse import parse

    i = normalise(ResearchIntent.model_validate(intent))
    probe = await select(i, real_mode("deep"), registry(), [Context("earth_geographic", parse(i.time, NOW), 1, now=NOW) for _ in i.asks])
    choice = {"choices": [{"ask_index": k, "chain_id": cs[0].id, "reason": "best"} for k, cs in probe.shortlist.items()], "extra_context": [], "decline": None}
    d, posted = deps(gateway([intent], [choice]))
    res = await answer(AskRequest(pid, tid, uid, intent["question"], mode="deep"), d)
    assert res.status == "waiting_review" and posted[-1]["kind"] == "plan" and posted[-1]["plan"]["chains"]


async def test_the_hard_time_limit_keeps_partial_findings(client, world, monkeypatch):
    uid, pid, tid = await thread_for(client)
    monkeypatch.setattr(service, "get_mode", lambda name: replace(real_mode(name), wall_hard_s=1.0))
    from icurus.execution.runners import Runners

    real = Runners(registry())

    async def slow(t, inputs):
        if t.capability == "algo.noaa_scales":
            await asyncio.sleep(30)
        return await real(t, inputs)

    d, _ = deps(gateway([EX["3_storm"]]), runners=slow)
    t0 = asyncio.get_running_loop().time()
    res = await answer(AskRequest(pid, tid, uid, EX["3_storm"]["question"]), d)
    assert asyncio.get_running_loop().time() - t0 < 5
    # the 1 s limit also changes the time term of the score, so ask 0 may be served by storm rank
    assert res.status == "complete" and any(f.title.startswith("Peak value") for f in res.findings)
    assert not any(f.title == "NOAA scale" for f in res.findings)
    lims = next(b for b in res.document["blocks"] if b["type"] == "limitations")["items"]
    assert any("time limit of 1 s was reached" in x for x in lims)


async def test_unavailable_asks_are_named(client, world):
    uid, pid, tid = await thread_for(client)
    # NGC 1300: Galaxy Zoo DESI and Zoobot are planned (the Chennai sea example became answerable
    # with Copernicus Marine in WP-10b, so it no longer serves here)
    d, _ = deps(gateway([EX["6_ngc1300"]]))
    res = await answer(AskRequest(pid, tid, uid, EX["6_ngc1300"]["question"]), d)
    assert res.status == "failed"
    lims = next(b for b in res.document["blocks"] if b["type"] == "limitations")["items"]
    assert any("data.gzdesi.lookup is planned" in x for x in lims)


async def test_refusal_and_clarify(client, world):
    uid, pid, tid = await thread_for(client)
    d, posted = deps(gateway([EX["refuse_quake"], EX["springfield"]]))
    res = await answer(AskRequest(pid, tid, uid, EX["refuse_quake"]["question"]), d)
    assert res.status == "complete" and res.document["label"] == "Refusal" and "Sun and space weather" in res.document["headline"]
    res2 = await answer(AskRequest(pid, tid, uid, EX["springfield"]["question"]), d)
    assert res2.status == "waiting_review" and posted[-1]["kind"] == "clarify" and len(posted[-1]["options"]) == 3


async def test_daily_quota(client, world, monkeypatch):
    uid, pid, tid = await thread_for(client)
    monkeypatch.setattr(settings(), "mode_daily_quota", {"base": 1, "mild": 1, "deep": 1})
    d, _ = deps(gateway([EX["refuse_quake"], EX["refuse_quake"]]))
    await answer(AskRequest(pid, tid, uid, "q"), d)
    with pytest.raises(Exception) as e:
        await answer(AskRequest(pid, tid, uid, "q"), d)
    assert getattr(e.value, "code", "") == "quota_exceeded"
    usage = (await client.get("/me/usage")).json()["answers"]
    assert usage["used_today"]["base"] == 1 and usage["remaining_today"]["base"] == 0


async def test_budget_refuses_past_the_ceiling():
    g = BudgetedGateway(gateway([EX["3_storm"], EX["3_storm"]]), token_ceiling=2500, max_calls=3)
    from icurus.understand.schema import ResearchIntent

    await g.structured("understand", "S", "U", ResearchIntent)
    with pytest.raises(EngineError, match="ceiling"):
        await g.structured("understand", "S" * 8000, "U", ResearchIntent)
    g2 = BudgetedGateway(gateway([EX["3_storm"]]), token_ceiling=6000, max_calls=1)
    await g2.structured("understand", "S", "U", ResearchIntent)
    with pytest.raises(EngineError, match="calls"):
        await g2.structured("understand", "S", "U", ResearchIntent)
    assert g2.usage()["llm_calls"] == 1


async def test_llm_calls_carry_the_answer(client, world):
    uid, pid, tid = await thread_for(client)

    async def rec(row):
        async with maker()() as db:
            db.add(LlmCall(**row))
            await db.commit()

    g = Gateway(RecordedTransport({"ResearchIntent": [{"content": EX["refuse_quake"], "tokens_in": 1000, "tokens_out": 200}]}), TokenScheduler(8000, 200000, 30, 1000), "openai/gpt-oss-120b", recorder=rec)
    d, _ = deps(g)
    res = await answer(AskRequest(pid, tid, uid, "q"), d)
    async with maker()() as db:
        assert await db.scalar(sql_select(LlmCall).where(LlmCall.answer_id == res.answer_id))
