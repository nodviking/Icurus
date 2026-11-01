from sqlalchemy import text

from icurus.db.session import engine
from tests.helpers import link_in_last_mail, signup


async def test_project_lifecycle_and_roles(client_factory):
    owner = client_factory()
    await signup(owner, "Dr. Rao")
    r = await owner.post("/projects", json={"name": "Joshimath slope study", "theme": "vegetation"})
    assert r.status_code == 201
    p = r.json()
    assert p["role"] == "owner" and p["owner"]["name"] == "Dr. Rao" and len(p["members"]) == 1
    assert [x["id"] for x in (await owner.get("/projects")).json()] == [p["id"]]

    # a signed-in non-member learns nothing (WS-01.d)
    stranger = client_factory()
    await signup(stranger, "Arjun Mehta")
    r = await stranger.get(f"/projects/{p['id']}")
    assert r.status_code == 403 and "Joshimath" not in r.text
    r = await stranger.post(f"/projects/{p['id']}/access-requests", json={"message": "Hi"})
    assert r.status_code == 201
    assert (await stranger.post(f"/projects/{p['id']}/access-requests", json={})).status_code == 429

    # invite an Editor (T12) and accept (AU-03.b)
    student = client_factory()
    s = await signup(student, "Ananya Sharma")
    r = await owner.post(f"/projects/{p['id']}/invitations", json={"email": s["email"], "role": "editor"})
    assert r.status_code == 201
    link = link_in_last_mail(s["email"])
    token = link.rsplit("/", 1)[1]
    view = (await student.get(f"/invitations/{token}")).json()
    assert view["status"] == "pending" and view["for_current_user"] is True and view["project"]["name"] == "Joshimath slope study"
    assert (await stranger.post(f"/invitations/{token}/accept")).json()["error"]["code"] == "other_email"
    r = await student.post(f"/invitations/{token}/accept")
    assert r.json() == {"project_id": p["id"], "role": "editor"}
    assert (await student.post(f"/invitations/{token}/accept")).status_code == 410  # single use

    # Editors may not do Owner things (R-16)
    r = await student.patch(f"/projects/{p['id']}", json={"name": "Renamed"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "role"
    r = await student.post(f"/projects/{p['id']}/invitations", json={"email": "x@y.org"})
    assert r.status_code == 403

    # the last Owner cannot leave
    assert (await owner.post(f"/projects/{p['id']}/leave")).json()["error"]["code"] == "last_owner"
    assert (await student.post(f"/projects/{p['id']}/leave")).status_code == 204

    assert (await owner.delete(f"/projects/{p['id']}")).status_code == 204
    assert (await owner.get(f"/projects/{p['id']}")).status_code == 404


async def test_demo_project_is_personal_and_marked(client_factory):
    c = client_factory()
    await signup(c)
    a = (await c.post("/projects/demo")).json()
    b = (await c.post("/projects/demo")).json()
    assert a["id"] == b["id"] and a["demo"] is True and a["role"] == "owner"


async def test_audit_log_is_append_only(client_factory):
    c = client_factory()
    await signup(c)
    async with engine().connect() as conn:
        n = (await conn.execute(text("select count(*) from audit_events"))).scalar()
        assert n > 0
        try:
            await conn.execute(text("delete from audit_events"))
            raise AssertionError("delete should have failed")
        except Exception as e:  # noqa: BLE001
            assert "append-only" in str(e)
