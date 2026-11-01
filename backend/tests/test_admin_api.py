"""WP-18: deployment-owner endpoints and the status rows for workers, data providers and the LLM
budget (ICU-BE-003 p. 57 Tables 34 and 35; G-5)."""

import pytest

from icurus.core.config import Settings, settings
from icurus.workers import health
from tests.helpers import signup


@pytest.fixture
def admin(monkeypatch):
    def make(email):
        monkeypatch.setattr(settings(), "admin_emails", [email.upper()])

    return make


async def test_admin_is_for_deployment_owners_only(client, admin):
    me = await signup(client)
    assert (await client.get("/admin/workers")).status_code == 403
    admin(me["email"])
    rows = (await client.get("/admin/workers")).json()
    assert {r["id"] for r in rows} == {"terra", "helios", "cosmos"}
    assert all("url" not in r for r in rows)  # the tunnel address never leaves the server
    b = (await client.get("/admin/llm/budget")).json()
    assert b["day"]["tokens_limit"] == settings().llm_tpd and b["mode_daily_quota"]["deep"] == settings().mode_daily_quota["deep"]


async def test_worker_check_updates_state_and_counts(client, admin, monkeypatch):
    me = await signup(client)
    admin(me["email"])
    unconfigured = Settings(_env_file=None)
    monkeypatch.setattr(health, "settings", lambda: unconfigured)
    w = (await client.post("/admin/workers/helios/check")).json()
    assert w["state"] == "not_configured"
    configured = Settings(_env_file=None, worker_cosmos_url="https://cosmos.example", worker_token="t", worker_secret="s" * 32)
    monkeypatch.setattr(health, "settings", lambda: configured)
    health._cache.clear()
    health._failures.clear()

    async def down(name):
        return None

    assert await health.check("cosmos", force=True, probe=down) != "offline"  # one failure is not enough
    assert await health.check("cosmos", force=True, probe=down) == "offline"

    async def up(name):
        return {"state": "ready", "gpus": [{"name": "Tesla T4", "memory_free_mb": 12000}], "self_test": {"results": {"model.zoobot.morphology": {"passed": True}}}}

    assert await health.check("cosmos", force=True, probe=up) == "online"
    assert await health.check("cosmos", probe=down) == "online"  # cached for 5 minutes
    rows = (await client.get("/admin/workers")).json()
    cosmos = next(r for r in rows if r["id"] == "cosmos")
    assert cosmos["requests_month"] >= 3 and cosmos["last_health"]["self_test"] == {"model.zoobot.morphology": True}
    assert (await client.post("/admin/workers/mars/check")).status_code == 404


async def test_status_has_workers_providers_and_the_llm_budget(client, monkeypatch):
    from icurus.api.routes import public

    async def ping(url, headers=None):
        return "working", 0.1

    monkeypatch.setattr(public, "_ping", ping)
    public._status_cache.update(t=0, v=None)
    rows = {s["id"]: s for s in (await client.get("/public/status")).json()["services"]}
    assert {"worker.terra", "worker.helios", "worker.cosmos", "data.swpc", "data.usgs", "data.openmeteo", "llm.budget"} <= set(rows)
    assert "models" not in rows  # the hard-coded row is gone (API-131)
    assert "tokens used" in rows["llm.budget"]["note"]
