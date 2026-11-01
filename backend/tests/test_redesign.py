"""Independent chats, project scoping, the run lifecycle, real depth differences, Recent Results and
checks on what is drawn (master redesign, 1 Nov 2026). HTTP throughout, with recorded model replies."""

import asyncio

import pytest
from sqlalchemy import select

from icurus.capabilities.registry import registry
from icurus.capabilities.select import Context
from icurus.capabilities.select import select as select_chains
from icurus.conversation.modes import mode as real_mode
from icurus.db.models import Answer, Message, Project, Result, Thread
from icurus.db.session import maker
from icurus.llm import gateway as gw_mod
from icurus.understand.extract import normalise
from icurus.understand.schema import ResearchIntent
from icurus.understand.timeparse import parse
from icurus.viz.geo import answer_geo, clean_geometry, clean_table
from tests.helpers import signup
from tests.test_modes import EX, NOW, gateway

DONE = ("complete", "failed", "waiting_review", "cancelled")


@pytest.fixture
def model(monkeypatch):
    replies: list[dict] = []
    monkeypatch.setattr(gw_mod, "gateway", lambda: gateway(replies))
    return replies


async def _workspace(client):
    return (await client.get("/me/workspace")).json()["id"]


async def _wait(client, pid, aid, done=DONE):
    for _ in range(400):
        a = (await client.get(f"/projects/{pid}/answers/{aid}")).json()
        if a.get("status") in done:
            return a
        await asyncio.sleep(0.02)
    raise AssertionError(f"answer stuck at {a}")


# ---------- independent chats ----------


async def test_independent_chat_has_no_project_and_uses_the_same_pipeline(client, world, model):
    me = await signup(client)
    wid = await _workspace(client)
    assert wid == await _workspace(client), "one workspace per user"
    assert wid not in [p["id"] for p in (await client.get("/projects")).json()], "the workspace is never listed"
    tid = (await client.post(f"/projects/{wid}/threads", json={})).json()["id"]
    async with maker()() as db:
        assert (await db.get(Thread, tid)).project_id is None

    model.append(EX["3_storm"])
    r = await client.post(f"/projects/{wid}/threads/{tid}/messages", json={"text": EX["3_storm"]["question"], "mode": "basic"})
    assert r.status_code == 201, r.text
    aid = r.json()["answer_id"]
    a = await _wait(client, wid, aid)
    assert a["status"] == "complete" and a["mode"] == "base" and a["visuals"]
    async with maker()() as db:
        row = await db.get(Answer, aid)
        assert row.project_id is None and row.created_by == me["id"]
    listed = (await client.get(f"/projects/{wid}/threads")).json()
    assert [t["id"] for t in listed] == [tid] and listed[0]["title"].startswith(EX["3_storm"]["question"][:20])


async def test_independent_chats_are_private_to_their_owner(client_factory, world, model):
    a, b = client_factory(), client_factory()
    await signup(a, "Asha Rao")
    await signup(b, "Ben Lee")
    wa, wb = await _workspace(a), await _workspace(b)
    assert wa != wb
    tid = (await a.post(f"/projects/{wa}/threads", json={})).json()["id"]
    model.append(EX["3_storm"])
    aid = (await a.post(f"/projects/{wa}/threads/{tid}/messages", json={"text": "How strong was the storm?", "mode": "base"})).json()["answer_id"]
    await _wait(a, wa, aid)
    # B, through B's own workspace, finds neither the Thread nor the answer; A's workspace refuses B
    assert (await b.get(f"/projects/{wb}/threads/{tid}")).status_code == 404
    assert (await b.get(f"/projects/{wb}/answers/{aid}")).status_code == 404
    assert (await b.get(f"/projects/{wa}/threads/{tid}")).status_code == 403
    assert (await b.get(f"/projects/{wb}/threads")).json() == []
    assert not (await b.get("/me/results")).json()["items"]


async def test_independent_chat_cannot_be_shared_or_managed(client):
    await signup(client)
    wid = await _workspace(client)
    tid = (await client.post(f"/projects/{wid}/threads", json={})).json()["id"]
    assert (await client.patch(f"/projects/{wid}/threads/{tid}", json={"visibility": "shared", "confirm": True})).status_code == 409
    assert (await client.delete(f"/projects/{wid}")).status_code == 409
    assert (await client.post(f"/projects/{wid}/invitations", json={"email": "x@example.org"})).status_code == 409


async def test_new_chat_reuses_only_an_empty_conversation_in_the_same_context(client):
    await signup(client)
    wid = await _workspace(client)
    pid = (await client.post("/projects", json={"name": "P"})).json()["id"]
    t1 = (await client.post(f"/projects/{pid}/threads", json={"reuse_empty": True})).json()["id"]
    assert (await client.post(f"/projects/{pid}/threads", json={"reuse_empty": True})).json()["id"] == t1
    t2 = (await client.post(f"/projects/{wid}/threads", json={"reuse_empty": True})).json()["id"]
    assert t2 != t1, "an empty project chat is not reused for an independent one"
    assert (await client.post(f"/projects/{pid}/threads", json={})).json()["id"] != t1


# ---------- project scoping ----------


async def test_threads_and_answers_do_not_cross_projects(client, world, model):
    await signup(client)
    p1 = (await client.post("/projects", json={"name": "One"})).json()["id"]
    p2 = (await client.post("/projects", json={"name": "Two"})).json()["id"]
    wid = await _workspace(client)
    tid = (await client.post(f"/projects/{p1}/threads", json={})).json()["id"]
    model.append(EX["3_storm"])
    aid = (await client.post(f"/projects/{p1}/threads/{tid}/messages", json={"text": "How strong was the storm?", "mode": "base"})).json()["answer_id"]
    await _wait(client, p1, aid)
    for other in (p2, wid):
        assert (await client.get(f"/projects/{other}/threads/{tid}")).status_code == 404
        assert (await client.get(f"/projects/{other}/answers/{aid}")).status_code == 404
        assert (await client.post(f"/projects/{other}/threads/{tid}/messages", json={"text": "hello?"})).status_code == 404
    async with maker()() as db:
        assert (await db.get(Answer, aid)).project_id == p1
    items = (await client.get(f"/me/results?project={p1}")).json()["items"]
    assert [i["id"] for i in items] == [aid] and items[0]["project"]["name"] == "One"
    assert (await client.get(f"/me/results?project={p2}")).json()["items"] == []


# ---------- the run lifecycle ----------


async def test_the_reply_exists_from_the_start_and_is_filled_in_place(client, world, model):
    await signup(client)
    pid = (await client.post("/projects", json={"name": "P"})).json()["id"]
    tid = (await client.post(f"/projects/{pid}/threads", json={})).json()["id"]
    model.append(EX["3_storm"])
    r = (await client.post(f"/projects/{pid}/threads/{tid}/messages", json={"text": "How strong was the storm?", "mode": "base"})).json()
    assert r["reply"]["kind"] == "answer" and r["reply"]["data"]["answer_id"] == r["answer_id"]
    await _wait(client, pid, r["answer_id"])
    await asyncio.sleep(0.1)
    msgs = (await client.get(f"/projects/{pid}/threads/{tid}")).json()["messages"]
    assistants = [m for m in msgs if m["role"] == "assistant"]
    assert len(assistants) == 1 and assistants[0]["id"] == r["reply"]["id"], "no second message"
    assert assistants[0]["data"]["status"] == "complete" and assistants[0]["text"]


async def test_an_unexpected_error_fails_the_answer_instead_of_hanging(client, world, model, monkeypatch):
    from icurus.conversation import service

    async def boom(*a, **k):
        raise RuntimeError("secret internals")

    monkeypatch.setattr(service, "understand", boom)
    await signup(client)
    pid = (await client.post("/projects", json={"name": "P"})).json()["id"]
    tid = (await client.post(f"/projects/{pid}/threads", json={})).json()["id"]
    aid = (await client.post(f"/projects/{pid}/threads/{tid}/messages", json={"text": "How strong was the storm?", "mode": "base"})).json()["answer_id"]
    a = await _wait(client, pid, aid)
    assert a["status"] == "failed" and a["error_code"] == "internal"
    assert "secret" not in str(a), "internals stay out of the response"
    async with maker()() as db:
        assert "secret internals" in (await db.get(Answer, aid)).error["detail"], "and are kept for debugging"
    assert (await client.post(f"/projects/{pid}/answers/{aid}/rerun", json={})).status_code == 202


async def test_deep_records_depth_and_run_starts_once(client, world, model):
    await signup(client)
    pid = (await client.post("/projects", json={"name": "P"})).json()["id"]
    tid = (await client.post(f"/projects/{pid}/threads", json={})).json()["id"]
    model.append(EX["3_storm"])
    aid = (await client.post(f"/projects/{pid}/threads/{tid}/messages", json={"text": "How strong was the storm?", "mode": "deep"})).json()["answer_id"]
    a = await _wait(client, pid, aid)
    assert a["status"] == "waiting_review" and a["mode"] == "deep" and a["requested_mode"] == "deep"
    plan = a["document"]["plan_id"]
    model.append(EX["3_storm"])
    assert (await client.post(f"/projects/{pid}/plans/{plan}/run", json={})).status_code == 202
    assert (await client.post(f"/projects/{pid}/plans/{plan}/run", json={})).status_code == 409, "a second press does not run it twice"
    assert (await _wait(client, pid, aid, ("complete", "failed", "cancelled")))["mode"] == "deep"


async def test_an_unknown_depth_is_refused_not_defaulted(client):
    await signup(client)
    pid = (await client.post("/projects", json={"name": "P"})).json()["id"]
    tid = (await client.post(f"/projects/{pid}/threads", json={})).json()["id"]
    assert (await client.post(f"/projects/{pid}/threads/{tid}/messages", json={"text": "How strong was the storm?", "mode": "extreme"})).status_code == 422


async def test_restart_recovery_ends_stuck_answers(client, world):
    from icurus.api.main import _recover_answers

    me = await signup(client)
    pid = (await client.post("/projects", json={"name": "P"})).json()["id"]
    tid = (await client.post(f"/projects/{pid}/threads", json={})).json()["id"]
    async with maker()() as db:
        a = Answer(project_id=pid, thread_id=tid, mode="mild", requested_mode="mild", status="running", created_by=me["id"], document={"request": {"question": "q"}})
        waiting = Answer(project_id=pid, thread_id=tid, mode="deep", requested_mode="deep", status="waiting_review", created_by=me["id"], document={"request": {"question": "q"}})
        db.add_all([a, waiting])
        await db.commit()
        ids = a.id, waiting.id
    await _recover_answers()
    assert (await client.get(f"/projects/{pid}/answers/{ids[0]}")).json()["status"] == "failed"
    assert (await client.get(f"/projects/{pid}/answers/{ids[1]}")).json()["status"] == "waiting_review", "waiting for the user is not stuck"
    msgs = (await client.get(f"/projects/{pid}/threads/{tid}")).json()["messages"]
    assert msgs[-1]["data"]["status"] == "failed" and "restarted" in msgs[-1]["text"]


# ---------- depth ----------


async def _selection(name: str, example: str):
    i = normalise(ResearchIntent.model_validate(EX[example]))
    return await select_chains(i, real_mode(name), registry(), [Context("earth_geographic", parse(i.time, NOW), 1, now=NOW) for _ in i.asks])


@pytest.mark.parametrize("example", ["2_joshimath", "3_storm"])
async def test_depth_changes_what_runs(example):
    """Without a model to choose, the modes still differ in the work they do."""
    base, mild, deep = [await _selection(m, example) for m in ("base", "mild", "deep")]
    n = lambda s: len(s.choice) + len(s.context_chains)
    available = sum(len(c) for c in deep.shortlist.values())
    assert not base.context_chains
    assert n(mild) >= min(real_mode("mild").chains[0], available)
    assert n(deep) >= min(real_mode("deep").chains[0], available)
    assert n(deep) >= n(mild) >= n(base)


def test_mode_configurations_are_distinct_and_ordered():
    b, m, d = real_mode("base"), real_mode("mild"), real_mode("deep")
    assert b.llm_tokens < m.llm_tokens < d.llm_tokens and b.wall_hard_s < m.wall_hard_s < d.wall_hard_s
    assert b.chains[1] <= m.chains[0] and m.chains[0] < d.chains[0] and b.visuals[1] <= m.visuals[1] < d.visuals[1]
    assert (b.plan_review, m.plan_review, d.plan_review) == ("inline", "optional", "required")


# ---------- Recent Results ----------


async def test_recent_results_are_newest_first_paged_and_deletable(client, world, model):
    await signup(client)
    pid = (await client.post("/projects", json={"name": "P"})).json()["id"]
    tid = (await client.post(f"/projects/{pid}/threads", json={})).json()["id"]
    ids = []
    for _ in range(3):
        model.append(EX["3_storm"])
        aid = (await client.post(f"/projects/{pid}/threads/{tid}/messages", json={"text": "How strong was the storm?", "mode": "base"})).json()["answer_id"]
        await _wait(client, pid, aid)
        ids.append(aid)
    page = (await client.get("/me/results?limit=2")).json()
    assert [i["id"] for i in page["items"]] == [ids[2], ids[1]] and page["next"]
    rest = (await client.get("/me/results", params={"limit": 2, "before": page["next"]})).json()
    assert [i["id"] for i in rest["items"]] == [ids[0]] and rest["next"] is None
    row = page["items"][0]
    assert row["status"] == "completed" and row["depth"] == "base" and row["datasets"] and row["domain"] == "sun" and row["thread_id"] == tid
    assert (await client.get("/projects")).json()[0]["result_count"] == 3, "answers count on the Project card"
    assert (await client.delete(f"/projects/{pid}/answers/{ids[2]}")).status_code == 204
    assert (await client.get("/projects")).json()[0]["result_count"] == 2
    assert ids[2] not in [i["id"] for i in (await client.get("/me/results")).json()["items"]]
    assert (await client.get(f"/projects/{pid}/answers/{ids[2]}")).status_code == 404
    msgs = (await client.get(f"/projects/{pid}/threads/{tid}")).json()["messages"]
    assert next(m for m in msgs if m["data"].get("answer_id") == ids[2])["data"]["status"] == "deleted"


async def test_a_result_cannot_be_deleted_by_a_stranger(client_factory):
    a, b = client_factory(), client_factory()
    await signup(a, "Asha Rao")
    await signup(b, "Ben Lee")
    pid = (await a.post("/projects", json={"name": "P"})).json()["id"]
    assert (await b.delete(f"/projects/{pid}/answers/none")).status_code == 403


# ---------- the Project form ----------


async def test_project_form_fields_and_contributors(client):
    from icurus.core import mail

    me = await signup(client)
    r = await client.post("/projects", json={"name": "  Glacier study ", "description": "Lakes", "theme": "water", "subdomain": "Glacial lakes", "ref": "GLOF-2026/01", "contributors": [{"email": "colleague@example.org"}, {"email": "COLLEAGUE@example.org"}, {"email": me["email"]}]})
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["name"] == "Glacier study" and p["subdomain"] == "Glacial lakes" and p["ref"] == "GLOF-2026/01"
    assert p["invited"] == ["colleague@example.org"]
    assert any(m["To"] == "colleague@example.org" for m in mail.outbox)
    assert (await client.post("/projects", json={"name": "Again", "ref": "GLOF-2026/01"})).status_code == 409
    assert (await client.post("/projects", json={"name": "Bad", "ref": "no spaces"})).status_code == 422
    assert (await client.post("/projects", json={"name": "   "})).status_code == 422
    assert (await client.post("/projects", json={"name": "Bad mail", "contributors": [{"email": "nope"}]})).status_code == 422
    s = (await client.patch(f"/projects/{p['id']}/settings", json={"subdomain": "Lakes", "ref": "GLOF-2"})).json()
    assert s["subdomain"] == "Lakes" and s["ref"] == "GLOF-2"


# ---------- what is drawn ----------


def test_tables_lose_bad_rows_and_keep_gaps():
    t, problems = clean_table({"columns": ["time", "kp"], "rows": [["2024-05-10T00:00:00Z", 8.0], ["not a date", 9.0], ["2024-05-11T00:00:00Z", float("nan")]]}, "line")
    assert [r[0] for r in t["rows"]] == ["2024-05-10T00:00:00Z", "2024-05-11T00:00:00Z"] and t["rows"][1][1] is None
    assert len(problems) == 2
    assert clean_table({"columns": ["time", "kp"], "rows": []}, "line")[0] is None
    assert clean_table({"columns": ["time", "kp"], "rows": [["2024-05-10", None]]}, "line")[0] is None, "nothing real to draw"
    places, _ = clean_table({"columns": ["lat", "lon"], "rows": [[30.5, 79.5], [95, 79], [30, 500000]]}, "map_points")
    assert places["rows"] == [[30.5, 79.5]]


def test_geometry_must_be_longitude_and_latitude():
    square = {"type": "Polygon", "coordinates": [[[79, 30], [80, 30], [80, 31], [79, 31], [79, 30]]]}
    assert clean_geometry(square) == square
    assert clean_geometry({"type": "Polygon", "coordinates": [[[500000, 3300000], [510000, 3300000], [510000, 3310000], [500000, 3300000]]]}) is None, "projected metres are refused"
    assert clean_geometry({"type": "Polygon", "coordinates": []}) is None
    assert clean_geometry(None) is None
    bowtie = clean_geometry({"type": "Polygon", "coordinates": [[[0, 0], [1, 1], [1, 0], [0, 1], [0, 0]]]})
    assert bowtie and bowtie["type"] in ("MultiPolygon", "GeometryCollection", "Polygon")


def test_geo_payload_is_empty_without_real_places():
    assert answer_geo([], None) is None
    notes: list[str] = []
    assert answer_geo([], {"name": "X", "geometry": {"type": "Point", "coordinates": [999, 999]}}, notes) is None
    assert notes and "X" in notes[0]
    geo = answer_geo([], {"name": "Y", "geometry": {"type": "Point", "coordinates": [79, 30]}})
    assert geo["features"][0]["properties"]["name"] == "Y" and geo["bbox"] == [79, 30, 79, 30]


async def test_visuals_carry_provenance(client, world, model):
    await signup(client)
    pid = (await client.post("/projects", json={"name": "P"})).json()["id"]
    tid = (await client.post(f"/projects/{pid}/threads", json={})).json()["id"]
    model.append(EX["3_storm"])
    aid = (await client.post(f"/projects/{pid}/threads/{tid}/messages", json={"text": "How strong was the storm?", "mode": "base"})).json()["answer_id"]
    a = await _wait(client, pid, aid)
    specs = [v for v in a["visuals"].values() if v["data"].get("finding")]
    assert specs and all(v["provenance"]["method"] and v["provenance"]["value_kind"] for v in specs)
    assert any(v["provenance"]["datasets"] for v in specs)


async def test_deleted_land_results_leave_the_list(client):
    me = await signup(client)
    pid = (await client.post("/projects", json={"name": "P"})).json()["id"]
    async with maker()() as db:
        db.add(Result(id="rtest.v1", lineage="rtest", version=1, project_id=pid, pipeline_id="x", title="R", theme="vegetation", status="complete", author_id=me["id"]))
        await db.commit()
        assert (await db.scalars(select(Project).where(Project.id == pid))).one()
        assert (await db.scalars(select(Message))).all() is not None
    assert [r["id"] for r in (await client.get(f"/projects/{pid}/results")).json()] == ["rtest.v1"]
    assert (await client.delete(f"/projects/{pid}/results/rtest.v1")).status_code == 204
    assert (await client.get(f"/projects/{pid}/results")).json() == []


async def test_deep_runs_by_itself_when_the_user_chose_that(client, world, model):
    await signup(client)
    pid = (await client.post("/projects", json={"name": "P"})).json()["id"]
    tid = (await client.post(f"/projects/{pid}/threads", json={})).json()["id"]
    model.append(EX["3_storm"])
    aid = (await client.post(f"/projects/{pid}/threads/{tid}/messages", json={"text": "How strong was the storm?", "mode": "deep", "auto_run": True})).json()["answer_id"]
    a = await _wait(client, pid, aid)
    assert a["status"] == "complete" and a["mode"] == "deep" and a["document"]["budget"]["chains"] >= 1
