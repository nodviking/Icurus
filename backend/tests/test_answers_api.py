"""WP-18: the changed and new endpoints for answers (ICU-BE-003 p. 57 Tables 34 and 35), through
HTTP, with the model replaced by recorded replies and the data sources by recorded responses."""

import asyncio

import pytest

from icurus.llm import gateway as gw_mod
from tests.test_modes import EX, gateway


async def _project_thread(client):
    from tests.helpers import signup

    me = await signup(client)
    pid = (await client.post("/projects", json={"name": "API"})).json()["id"]
    tid = (await client.post(f"/projects/{pid}/threads", json={"title": "Q"})).json()["id"]
    return me, pid, tid


async def _wait(client, pid, aid, done=("complete", "failed", "waiting_review", "cancelled")):
    for _ in range(300):
        a = (await client.get(f"/projects/{pid}/answers/{aid}")).json()
        if a["status"] in done:
            return a
        await asyncio.sleep(0.02)
    raise AssertionError(f"answer stuck at {a['status']}")


@pytest.fixture
def model(monkeypatch):
    replies: list[dict] = []
    monkeypatch.setattr(gw_mod, "gateway", lambda: gateway(replies))
    return replies


async def test_ask_with_a_mode_returns_the_answer_and_its_parts(client, world, model):
    model.append(EX["3_storm"])
    _, pid, tid = await _project_thread(client)
    r = await client.post(f"/projects/{pid}/threads/{tid}/messages", json={"text": EX["3_storm"]["question"], "mode": "base"})
    assert r.status_code == 201 and r.json()["answer_id"]
    aid = r.json()["answer_id"]
    a = await _wait(client, pid, aid)
    assert a["status"] == "complete" and a["document"]["trust"]["grade"] and a["visuals"]
    findings = (await client.get(f"/projects/{pid}/answers/{aid}/findings")).json()
    assert findings and all("display" in f for f in findings)
    trace = (await client.get(f"/projects/{pid}/answers/{aid}/trace")).json()
    assert trace["intent"]["asks"] and trace["candidates"] and "chosen" in trace["choice"]
    vid = next(iter(a["visuals"]))
    assert (await client.get(f"/projects/{pid}/visuals/{vid}")).json()["accessibility"]["summary"]
    png = await client.get(f"/projects/{pid}/visuals/{vid}/image.png")
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"
    # the results list shows answers next to land Results, and the detail returns the document
    rows = (await client.get(f"/projects/{pid}/results")).json()
    assert any(x["kind"] == "answer" and x["id"] == aid and x["mode"] == "base" for x in rows)
    one = (await client.get(f"/projects/{pid}/results/{aid}")).json()
    assert one["kind"] == "answer" and one["document"]["headline"]


async def test_exports(client, world, model):
    model.append(EX["3_storm"])
    _, pid, tid = await _project_thread(client)
    aid = (await client.post(f"/projects/{pid}/threads/{tid}/messages", json={"text": "q", "mode": "base"})).json()["answer_id"]
    await _wait(client, pid, aid)
    md = await client.get(f"/projects/{pid}/answers/{aid}/export?format=md")
    assert md.status_code == 200 and md.text.startswith("# ") and "{f_" not in md.text and "## Sources" in md.text
    js = (await client.get(f"/projects/{pid}/answers/{aid}/export?format=json")).json()
    assert js["findings"] and js["trace"]["candidates"]
    nb = (await client.get(f"/projects/{pid}/answers/{aid}/export?format=ipynb")).json()
    assert nb["nbformat"] == 4 and any(c["cell_type"] == "code" for c in nb["cells"])
    pdf = await client.get(f"/projects/{pid}/answers/{aid}/export?format=pdf")
    assert pdf.content[:4] == b"%PDF"


async def test_rerun_makes_a_new_version_and_cancel(client, world, model):
    model += [EX["3_storm"], EX["3_storm"]]
    _, pid, tid = await _project_thread(client)
    aid = (await client.post(f"/projects/{pid}/threads/{tid}/messages", json={"text": "q", "mode": "base"})).json()["answer_id"]
    await _wait(client, pid, aid)
    r = (await client.post(f"/projects/{pid}/answers/{aid}/rerun", json={"mode": "base"})).json()
    again = await _wait(client, pid, r["answer_id"])
    assert again["parent_id"] == aid and again["version"] == 2 and again["status"] == "complete"
    assert (await client.post(f"/projects/{pid}/answers/{aid}/cancel")).status_code == 409  # finished


async def test_deep_plan_sheet_patch_and_run(client, world, model):
    from icurus.capabilities.registry import registry
    from icurus.capabilities.select import Context, select
    from icurus.conversation.modes import mode
    from icurus.understand.extract import normalise
    from icurus.understand.schema import ResearchIntent
    from icurus.understand.timeparse import parse
    from tests.test_modes import NOW

    i = normalise(ResearchIntent.model_validate(EX["2_joshimath"]))
    probe = await select(i, mode("deep"), registry(), [Context("earth_geographic", parse(i.time, NOW), 1, now=NOW) for _ in i.asks])
    choice = {"choices": [{"ask_index": k, "chain_id": cs[0].id, "reason": "best"} for k, cs in probe.shortlist.items()], "extra_context": [], "decline": None}
    model.append(EX["2_joshimath"])
    _, pid, tid = await _project_thread(client)
    from icurus.llm import gateway as g2

    g2_replies = [EX["2_joshimath"], EX["2_joshimath"]]
    from tests.test_modes import gateway as make

    real = g2.gateway
    g2.gateway = lambda: make(g2_replies, [choice, choice])
    try:
        aid = (await client.post(f"/projects/{pid}/threads/{tid}/messages", json={"text": EX["2_joshimath"]["question"], "mode": "deep"})).json()["answer_id"]
        a = await _wait(client, pid, aid)
        assert a["status"] == "waiting_review" and a["document"]["plan_id"]
        plan_id = a["document"]["plan_id"]
        plan = (await client.get(f"/projects/{pid}/plans/{plan_id}")).json()
        assert plan["kind"] == "task_graph" and plan["graph"]["tasks"] and plan["candidates"]
        sig = plan["candidates"][0]["chain"]
        patched = (await client.patch(f"/projects/{pid}/plans/{plan_id}", json={"choice": {"0": sig}})).json()
        assert patched["edits"]["choice"] == {"0": sig}
        run = await client.post(f"/projects/{pid}/plans/{plan_id}/run", json={})
        assert run.status_code == 202
        done = await _wait(client, pid, aid, done=("complete", "failed"))
        assert done["status"] in ("complete", "failed") and done["document"]["request"]["overrides"]["choice"] == {"0": sig}
    finally:
        g2.gateway = real


async def test_clarify_choice_resolves_the_target(client, world, model):
    model += [EX["springfield"], EX["springfield"]]
    _, pid, tid = await _project_thread(client)
    aid = (await client.post(f"/projects/{pid}/threads/{tid}/messages", json={"text": EX["springfield"]["question"], "mode": "base"})).json()["answer_id"]
    a = await _wait(client, pid, aid)
    assert a["status"] == "waiting_review"
    thread = (await client.get(f"/projects/{pid}/threads/{tid}")).json()
    q = next(m for m in thread["messages"] if m["kind"] == "clarify")
    r = await client.post(f"/projects/{pid}/threads/{tid}/messages/{q['id']}/choose", json={"choice": "Springfield, Illinois, United States"})
    assert r.status_code == 202 and r.json()["answer_id"] == aid
    after = await _wait(client, pid, aid, done=("complete", "failed"))
    assert after["document"]["request"]["targets"][0]["name"] == "Springfield, Illinois, United States"


async def test_target_search(client, world):
    from tests.helpers import signup

    await signup(client)
    out = (await client.get("/targets/resolve", params={"q": "Springfield", "frame": "earth_geographic"})).json()
    assert len(out) == 3 and all(o["frame"] == "earth_geographic" and o["geometry"] for o in out)


async def test_old_messages_without_a_mode_keep_the_land_flow(client, world):
    _, pid, tid = await _project_thread(client)
    r = await client.post(f"/projects/{pid}/threads/{tid}/messages", json={"text": "hello there"})
    assert r.status_code == 201 and "answer_id" not in r.json()


async def test_answer_visual_goes_into_the_paper(client, world, model):
    model.append(EX["3_storm"])
    _, pid, tid = await _project_thread(client)
    aid = (await client.post(f"/projects/{pid}/threads/{tid}/messages", json={"text": "q", "mode": "base"})).json()["answer_id"]
    a = await _wait(client, pid, aid)
    vid = next(iter(a["visuals"]))
    b = await client.post(f"/projects/{pid}/paper/blocks", json={"type": "figure", "content": {"visual_id": vid}})
    assert b.status_code == 201, b.text
    assert b.json()["content"]["visual_id"] == vid and b.json()["content"]["number"] == 1 and b.json()["content"]["caption"]
    bad = await client.post(f"/projects/{pid}/paper/blocks", json={"type": "figure", "content": {"visual_id": "nope"}})
    assert bad.status_code == 422
