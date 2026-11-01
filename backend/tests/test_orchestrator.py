"""The Ask flow (WS-02) with a scripted model: understand, clarify, plan, run, answer with citations."""

import asyncio

import pytest

from icurus.orchestrator import llm as llm_mod
from icurus.orchestrator.explain import Sentence, cite_check, fields_of
from tests.helpers import link_in_last_mail, signup

JOSH = {"name": "Joshimath", "display_name": "Joshimath, Chamoli, Uttarakhand, India", "type": "town", "parent": "Chamoli, Uttarakhand, India", "geometry": {"type": "Polygon", "coordinates": [[[79.55, 30.54], [79.58, 30.54], [79.58, 30.57], [79.55, 30.57], [79.55, 30.54]]]}, "area_km2": 9.6, "lat": 30.555, "lon": 79.564, "osm": "node/1"}
JOSH2 = {**JOSH, "name": "Joshimath", "type": "administrative", "parent": "Uttarakhand, India", "lat": 30.7, "lon": 79.7, "osm": "relation/2", "area_km2": 2400}


def understanding(**kw):
    base = {"in_scope": True, "intent": "change_quantification", "theme": "vegetation", "place_text": "Joshimath", "around": True, "periods": [{"label": "before", "year": 2022}, {"label": "after", "year": 2024}], "title": "Vegetation change"}
    return {**base, **kw}


@pytest.fixture
def places(monkeypatch):
    from icurus.api.routes import regions

    box = {"q": [JOSH]}

    async def fake(q):
        return box["q"]

    monkeypatch.setattr(regions, "find_places", fake)
    return box


@pytest.fixture
def scripted():
    def make(**replies):
        s = llm_mod.ScriptedLLM(replies)
        llm_mod.set_llm(s)
        return s

    yield make
    llm_mod.set_llm(None)


async def thread(c, pid):
    return (await c.post(f"/projects/{pid}/threads", json={})).json()["id"]


async def messages(c, pid, tid, until, tries=200):
    for _ in range(tries):
        t = (await c.get(f"/projects/{pid}/threads/{tid}")).json()
        if until(t["messages"]):
            return t
        await asyncio.sleep(0.03)
    raise AssertionError(t["messages"])


async def setup(c):
    await signup(c)
    return (await c.post("/projects", json={"name": "Joshimath slope study"})).json()["id"]


async def test_question_to_plan_with_assumptions(client_factory, scripted, places):
    scripted(understand=[understanding()])
    c = client_factory()
    pid = await setup(c)
    tid = await thread(c, pid)
    r = await c.post(f"/projects/{pid}/threads/{tid}/messages", json={"text": "How much vegetation was lost around Joshimath between 2022 and 2024?"})
    assert r.status_code == 201
    t = await messages(c, pid, tid, lambda ms: any(m["kind"] == "plan" for m in ms))
    kinds = [m["kind"] for m in t["messages"]]
    assert kinds == ["text", "understanding", "plan"]
    slots = {s["label"]: s["value"] for s in t["messages"][1]["data"]["slots"]}
    assert slots["Place"].startswith("Joshimath") and slots["Periods"] == "autumn 2022 and autumn 2024" and slots["Theme"] == "vegetation change"
    plan = (await c.get(f"/projects/{pid}/plans/{t['messages'][2]['data']['plan_id']}")).json()
    fields = {a["field"]: a for a in plan["assumptions"]}
    assert "5 km buffer" in fields["buffer_km"]["text"] and fields["season"]["value"] == "post_monsoon"
    assert plan["plan"]["periods"] == [{"label": "before", "window": "2022-10-01/2022-11-15"}, {"label": "after", "window": "2024-10-01/2024-11-15"}]
    assert t["status"] == "Plan waiting for review" and "Joshimath" in t["title"]
    regions = (await c.get(f"/projects/{pid}/regions")).json()
    assert {r["source"] for r in regions} == {"place", "buffer"}


async def test_ambiguous_place_asks_and_resumes(client_factory, scripted, places):
    places["q"] = [JOSH, JOSH2]
    scripted(understand=[understanding(around=False)])
    c = client_factory()
    pid = await setup(c)
    tid = await thread(c, pid)
    await c.post(f"/projects/{pid}/threads/{tid}/messages", json={"text": "Vegetation loss in Joshimath 2022 to 2024?"})
    t = await messages(c, pid, tid, lambda ms: any(m["kind"] == "clarify" for m in ms))
    q = next(m for m in t["messages"] if m["kind"] == "clarify")
    assert len(q["data"]["choices"]) == 3 and q["data"]["choices"][-1]["id"] == "draw"
    assert (await c.post(f"/projects/{pid}/threads/{tid}/messages/{q['id']}/choose", json={"choice": "place:1"})).status_code == 202
    t = await messages(c, pid, tid, lambda ms: any(m["kind"] == "plan" for m in ms))
    assert (await c.post(f"/projects/{pid}/threads/{tid}/messages/{q['id']}/choose", json={"choice": "place:0"})).status_code == 409


async def test_out_of_scope_has_no_numbers(client_factory, scripted, places):
    scripted(understand=[{"in_scope": False, "scope_reason": "ICURUS works with satellite data of the land surface, so it cannot classify 200 galaxies.", "nearest_themes": ["vegetation", "water"]}])
    c = client_factory()
    pid = await setup(c)
    tid = await thread(c, pid)
    await c.post(f"/projects/{pid}/threads/{tid}/messages", json={"text": "Can you classify the galaxies in this telescope image?"})
    t = await messages(c, pid, tid, lambda ms: any(m["kind"] == "scope" for m in ms))
    m = next(m for m in t["messages"] if m["kind"] == "scope")
    assert "200" not in m["text"] and [x["id"] for x in m["data"]["themes"]] == ["vegetation", "water"]


async def test_run_from_thread_is_answered_with_citations(client_factory, scripted, places, fake_engine):
    scripted(
        understand=[understanding()],
        explain=[
            {
                "sentences": [
                    {"text": "After checks, 2.70 km² of vegetation was lost.", "cites": ["values.after_checks_km2"]},
                    {"text": "Before checks the loss was 4.80 km², because 38 % is on sunlit slopes.", "cites": ["values.before_checks_km2"]},
                    {"text": "The grade is B, which is provisional.", "cites": ["grade"]},
                ]
            }
        ],
    )
    c = client_factory()
    pid = await setup(c)
    tid = await thread(c, pid)
    await c.post(f"/projects/{pid}/threads/{tid}/messages", json={"text": "How much vegetation was lost around Joshimath between 2022 and 2024?"})
    t = await messages(c, pid, tid, lambda ms: any(m["kind"] == "plan" for m in ms))
    plan_msg = next(m for m in t["messages"] if m["kind"] == "plan")
    run = (await c.post(f"/projects/{pid}/plans/{plan_msg['data']['plan_id']}/run", json={})).json()
    t = await messages(c, pid, tid, lambda ms: any(m["kind"] == "answer" for m in ms))
    plan_msg = next(m for m in t["messages"] if m["kind"] == "plan")
    assert plan_msg["data"]["result_id"] == run["result_id"]  # the plan card became a progress card
    ans = next(m for m in t["messages"] if m["kind"] == "answer")
    texts = [s["text"] for s in ans["data"]["sentences"]]
    # "38 %" is not a cited value, so that sentence is removed (R-4)
    assert texts == ["After checks, 2.70 km² of vegetation was lost.", "The grade is B, which is provisional."]
    assert ans["data"]["sentences"][0]["cites"][0]["path"] == "values.after_checks_km2"
    assert t["status"] == "Answer ready · grade B"


async def test_private_threads_are_private(client_factory, scripted, places):
    scripted(understand=[])
    owner = client_factory()
    pid = await setup(owner)
    tid = await thread(owner, pid)
    other = client_factory()
    o = await signup(other, "Arjun Mehta")
    await owner.post(f"/projects/{pid}/invitations", json={"email": o["email"], "role": "editor"})
    await other.post(f"/invitations/{link_in_last_mail(o['email']).rsplit('/', 1)[1]}/accept")
    assert (await other.get(f"/projects/{pid}/threads/{tid}")).status_code == 403
    assert (await other.get(f"/projects/{pid}/threads")).json() == []
    assert (await owner.patch(f"/projects/{pid}/threads/{tid}", json={"visibility": "shared"})).json()["error"]["code"] == "confirm_share"
    assert (await owner.patch(f"/projects/{pid}/threads/{tid}", json={"visibility": "shared", "confirm": True})).status_code == 200
    assert (await other.get(f"/projects/{pid}/threads/{tid}")).status_code == 200
    # members talk to each other in a shared Thread without calling the assistant
    r = await other.post(f"/projects/{pid}/threads/{tid}/messages", json={"text": "Flood layer is ready, have a look"})
    assert r.status_code == 201


def test_citation_check_unit():
    r = {"values": {"after_checks_km2": 2.7, "before_checks_km2": 4.8, "no_valid_data_km2": 0.1, "coverage": 0.96, "confounded_share": 0.44, "explained_by_check_km2": {"CC-2": 1.8}}, "checks": [{"id": "CC-2", "name": "Terrain illumination", "status": "warn", "reason": "x", "affected_share": 0.38}], "grade": "B"}
    f = fields_of(r)
    kept = cite_check(
        [
            Sentence(text="CC-2 explains 38 % of the loss.", cites=["checks.cc2.affected_share"]),
            Sentence(text="That is 39 % of the loss.", cites=["checks.cc2.affected_share"]),
            Sentence(text="Between 2022 and 2024 the slopes lost 1.80 km² to illumination effects.", cites=["values.explained_by_check_km2.CC-2"]),
            Sentence(text="The area is famous for pilgrims.", cites=[]),
        ],
        f,
        {"2022", "2024"},
    )
    assert [k["text"][:8] for k in kept] == ["CC-2 exp", "Between "]
