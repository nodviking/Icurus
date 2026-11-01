from tests.helpers import link_in_last_mail, signup


async def test_signup_verify_login_logout(client_factory):
    c = client_factory()
    u = await signup(c, verify=False)
    assert u["email_verified"] is False
    assert (await c.get("/auth/me")).status_code == 200  # a session starts at sign-up

    # unverified users cannot create Projects (AU-02.b)
    r = await c.post("/projects", json={"name": "Joshimath slope study"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "unverified"

    token = link_in_last_mail(u["email"]).split("token=")[1]
    r = await c.get(f"/auth/verify?token={token}")
    assert r.status_code == 303 and r.headers["location"].endswith("/signup/welcome")
    assert (await c.get("/auth/me")).json()["email_verified"] is True
    # verification links are single use
    assert (await c.get(f"/auth/verify?token={token}")).headers["location"].endswith("expired=1")

    assert (await c.post("/auth/logout")).status_code == 204
    c.cookies.clear()
    assert (await c.get("/auth/me")).status_code == 401

    d = client_factory()
    r = await d.post("/auth/login", json={"email": u["email"], "password": "wrong password!"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "bad_credentials"
    r = await d.post("/auth/login", json={"email": u["email"], "password": "correct horse battery"})
    assert r.status_code == 200 and "icurus_session" in d.cookies


async def test_errors_have_one_shape_and_a_trace_id(client):
    r = await client.post("/auth/signup", json={"name": "", "email": "nope", "password": "short"})
    assert r.status_code == 422
    body = r.json()["error"]
    assert body["code"] == "invalid" and {d["field"] for d in body["detail"]} >= {"email", "password"}
    assert r.headers["x-trace-id"]


async def test_duplicate_email(client_factory):
    c = client_factory()
    u = await signup(c)
    r = await client_factory().post("/auth/signup", json={"name": "Someone", "email": u["email"], "password": "another long password"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "email_taken"


async def test_desktop_login_returns_a_bearer_token(client_factory):
    c = client_factory()
    u = await signup(c)
    d = client_factory()
    r = await d.post("/auth/login", json={"email": u["email"], "password": "correct horse battery", "client": "desktop"})
    tok = r.json()["token"]
    assert "icurus_session" not in d.cookies
    me = await client_factory().get("/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert me.json()["email"] == u["email"]


async def test_reset_password_signs_out_other_devices(client_factory):
    a = client_factory()
    u = await signup(a)
    b = client_factory()
    assert (await b.post("/auth/reset", json={"email": u["email"]})).status_code == 204
    # the same answer for unknown emails (AU-01.c)
    assert (await b.post("/auth/reset", json={"email": "nobody@nowhere.org"})).status_code == 204
    token = link_in_last_mail(u["email"]).rsplit("/", 1)[1]
    r = await b.post("/auth/reset/confirm", json={"token": token, "password": "a brand new passphrase", "sign_out_others": True})
    assert r.status_code == 200
    assert (await a.get("/auth/me")).status_code == 401
    assert (await b.get("/auth/me")).status_code == 200
    r = await b.post("/auth/reset/confirm", json={"token": token, "password": "a brand new passphrase"})
    assert r.json()["error"]["code"] == "token_expired"


async def test_magic_link(client_factory):
    a = client_factory()
    u = await signup(a)
    b = client_factory()
    await b.post("/auth/magic-link", json={"email": u["email"], "next": "/projects/p1?comment=c21"})
    token = link_in_last_mail(u["email"]).split("token=")[1]
    r = await b.get(f"/auth/magic?token={token}")
    assert r.status_code == 303 and r.headers["location"].endswith("/projects/p1?comment=c21")
    assert (await b.get("/auth/me")).status_code == 200


async def test_desktop_signup_gets_a_bearer_token_not_a_cookie(client_factory):
    c = client_factory()
    r = await c.post("/auth/signup", json={"name": "Kabir Das", "email": "kabir.desktop@sdma.gov.in", "password": "correct horse battery", "client": "desktop"})
    assert r.status_code == 200 and r.json()["token"] and "icurus_session" not in c.cookies
    me = await client_factory().get("/auth/me", headers={"Authorization": f"Bearer {r.json()['token']}"})
    assert me.json()["name"] == "Kabir Das"
