"""Sharing (WS-13), Snapshots and their public viewer (PB-03), notifications and settings (AC-02, AC-03)."""

import asyncio

from icurus.engine.geo import buffer_km
from tests.helpers import link_in_last_mail, signup

JOSH = buffer_km({"type": "Point", "coordinates": [79.5644, 30.555]}, 5)
PLAN = {"theme": "vegetation", "periods": [{"label": "before", "window": "2022-10-01/2022-11-15"}, {"label": "after", "window": "2024-10-01/2024-11-15"}]}


async def project_with_result(c):
    await signup(c, "Tushar Uniyal")
    pid = (await c.post("/projects", json={"name": "Joshimath slope study"})).json()["id"]
    reg = (await c.post(f"/projects/{pid}/regions", json={"name": "Joshimath, 5 km buffer", "geometry": JOSH})).json()
    plan = (await c.post(f"/projects/{pid}/plans", json={"plan": {**PLAN, "region": {"ref": f"region:{reg['id']}"}}})).json()
    rid = (await c.post(f"/projects/{pid}/plans/{plan['id']}/run", json={})).json()["result_id"]
    for _ in range(100):
        if (await c.get(f"/projects/{pid}/results/{rid}")).json()["status"] == "complete":
            break
        await asyncio.sleep(0.05)
    return pid, rid


async def join(owner, other, pid, name, role):
    u = await signup(other, name)
    await owner.post(f"/projects/{pid}/invitations", json={"email": u["email"], "role": role})
    await other.post(f"/invitations/{link_in_last_mail(u['email']).rsplit('/', 1)[1]}/accept")
    return u


async def test_members_and_roles(client_factory, fake_engine):
    owner = client_factory()
    pid, _ = await project_with_result(owner)
    ed = client_factory()
    e = await join(owner, ed, pid, "Ananya Sharma", "editor")
    m = (await owner.get(f"/projects/{pid}/members")).json()
    assert [x["role"] for x in m["members"]] == ["owner", "editor"] and m["pending"] == []
    await owner.post(f"/projects/{pid}/invitations", json={"email": "s.gupta@university.ac.in", "role": "viewer"})
    m = (await owner.get(f"/projects/{pid}/members")).json()
    assert m["pending"][0]["email"] == "s.gupta@university.ac.in" and m["pending"][0]["status"] == "Waiting"
    assert (await ed.get(f"/projects/{pid}/members")).json()["pending"] == []  # only Owners see invitations
    inv = m["pending"][0]["id"]
    assert (await owner.post(f"/projects/{pid}/invitations/{inv}/resend")).status_code == 202
    assert (await owner.delete(f"/projects/{pid}/invitations/{inv}")).status_code == 204
    assert (await owner.patch(f"/projects/{pid}/members/{e['id']}", json={"role": "viewer"})).json()["role"] == "viewer"
    me = (await owner.get("/me")).json()
    assert (await owner.patch(f"/projects/{pid}/members/{me['id']}", json={"role": "editor"})).json()["error"]["code"] == "last_owner"
    notes = (await ed.get("/me/notifications?tab=invitations")).json()
    assert any(n["kind"] == "role_changed" for n in notes["items"]) and notes["unread"] >= 1
    assert (await ed.post("/me/notifications/read", json={})).status_code == 204
    assert (await ed.get("/me/notifications")).json()["unread"] == 0


async def test_snapshot_lifecycle(client_factory, fake_engine):
    owner = client_factory()
    pid, rid = await project_with_result(owner)
    ed = client_factory()
    await join(owner, ed, pid, "Ananya Sharma", "editor")
    r = await ed.post(f"/projects/{pid}/snapshots", json={"kind": "result", "result_id": rid})
    assert r.status_code == 403 and "Owners" in r.json()["error"]["message"]  # OQ-13 reserved
    snap = (await owner.post(f"/projects/{pid}/snapshots", json={"kind": "result", "result_id": rid})).json()
    assert snap["url"].endswith(snap["token"])
    anon = client_factory()
    v = (await anon.get(f"/public/snapshots/{snap['token']}")).json()
    assert v["frozen"]["grade"] == "B" and v["frozen"]["project"]["name"] == "Joshimath slope study" and v["shared_by"] == "Tushar Uniyal"
    assert "url" not in v["frozen"]["layers"][0]  # layers go through the Snapshot
    pv = await anon.get(f"/public/snapshots/{snap['token']}/preview.png")
    assert pv.status_code == 200 and pv.headers["content-type"] == "image/png"
    t = await anon.get(f"/public/snapshots/{snap['token']}/tiles/0/12/2953/1682.png")
    assert t.status_code == 200
    assert (await owner.get(f"/projects/{pid}/snapshots")).json()[0]["views"] == 1
    assert (await owner.delete(f"/projects/{pid}/snapshots/{snap['id']}")).status_code == 204
    w = await anon.get(f"/public/snapshots/{snap['token']}")
    assert w.status_code == 410 and w.json()["error"]["message"] == "This Snapshot was withdrawn." and "Joshimath" not in w.text
    assert (await anon.get(f"/public/snapshots/{snap['token']}/tiles/0/12/2953/1682.png")).status_code == 410
    assert (await anon.get("/public/snapshots/nope")).status_code == 404


async def test_account_settings(client_factory, fake_engine):
    a = client_factory()
    pid, _ = await project_with_result(a)
    prefs = (await a.get("/me/notification-prefs")).json()
    assert {p["kind"]: p["email"] for p in prefs}["mentioned_thread"] is True
    assert (await a.put("/me/notification-prefs", json={"kind": "invited", "channel": "app", "on": False})).json()["error"]["code"] == "fixed"
    assert (await a.put("/me/notification-prefs", json={"kind": "run_finished", "channel": "email", "on": True})).json()["on"] is True
    me = (await a.patch("/me/profile", json={"affiliation": "HNB Garhwal University"})).json()
    assert me["affiliation"] == "HNB Garhwal University" and me["password"] is True and me["google"] is False
    assert (await a.post("/me/google/disconnect")).status_code == 204  # a password exists
    sessions = (await a.get("/me/sessions")).json()
    assert len(sessions) == 1 and sessions[0]["current"]
    assert (await a.post("/me/password", json={"current": "wrong", "new": "a much better passphrase"})).status_code == 401
    assert (await a.post("/me/password", json={"current": "correct horse battery", "new": "a much better passphrase"})).status_code == 204
    assert (await a.get("/me/delete-check")).json()["blocking"] == [{"id": pid, "name": "Joshimath slope study"}]
    me = (await a.get("/me")).json()
    assert (await a.post("/me/delete", json={"confirm_email": me["email"]})).json()["error"]["code"] == "only_owner"
    usage = (await a.get("/me/usage")).json()
    assert usage["runs"] == 1 and usage["units_used"] > 0
