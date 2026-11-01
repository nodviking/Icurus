"""A non-development deployment refuses to start with development secrets (NF-12)."""

from icurus.core.config import Settings, check_production


def test_dev_starts_with_defaults():
    assert check_production(Settings(env="dev")) == []


def test_production_refuses_dev_secret_and_insecure_cookies():
    problems = check_production(Settings(env="prod", _env_file=None))
    assert any("SECRET_KEY" in p for p in problems)
    assert any("COOKIE_SECURE" in p for p in problems)
    assert any("WEB_ORIGIN" in p for p in problems)


def test_production_with_real_settings_starts():
    s = Settings(env="prod", secret_key="x" * 48, cookie_secure=True, web_origin="https://icurus.app")
    assert check_production(s) == []


# ---- ICU-BE-003 research engine settings (WP-01) ----


def test_research_engine_defaults():
    s = Settings(_env_file=None)
    assert s.llm_model_small == "openai/gpt-oss-20b"
    assert (s.llm_tpm, s.llm_tpd, s.llm_rpm, s.llm_rpd) == (8000, 200000, 30, 1000)
    # Q-1: Table 17 ceilings are the hard limits, Table 7 the typical use
    assert s.mode_tokens_max == {"base": 6000, "mild": 12000, "deep": 40000}
    assert s.mode_tokens_typical == {"base": 4500, "mild": 9000, "deep": 30000}
    # Q-2: answers per user per day, beside the compute unit quotas
    assert s.mode_daily_quota == {"base": 40, "mild": 15, "deep": 3}
    assert s.user_quota_units == 500.0
    assert s.worker_urls() == {"terra": "", "helios": "", "cosmos": ""}
    assert (s.worker_health_ttl_s, s.worker_offline_recheck_s, s.worker_month_requests, s.worker_quota_warn) == (300, 600, 20000, 0.7)
    assert s.exchange_put_ttl_s == 1800
    assert s.cache_ttl == {"realtime": 300, "forecast": 3600, "recent": 21600, "archive": 2592000, "static": None}
    assert s.user_agent.startswith("ICURUS/1.0")
    # secrets are empty by default
    for secret in (s.worker_token, s.worker_secret, s.exchange_access_key, s.exchange_secret_key, s.copernicus_marine_password, s.cds_api_key):
        assert secret == ""


def test_mode_budgets_read_json_from_the_environment(monkeypatch):
    monkeypatch.setenv("ICURUS_MODE_DAILY_QUOTA", '{"base": 10, "mild": 5, "deep": 1}')
    assert Settings(_env_file=None).mode_daily_quota == {"base": 10, "mild": 5, "deep": 1}


def test_production_refuses_a_short_worker_secret_once_a_worker_is_set():
    good = {"env": "prod", "secret_key": "x" * 48, "cookie_secure": True, "web_origin": "https://icurus.app", "_env_file": None}
    assert check_production(Settings(**good, worker_secret="short")) == []  # no worker URL: not needed
    problems = check_production(Settings(**good, worker_terra_url="https://terra.ngrok.app", worker_secret="short"))
    assert any("WORKER_SECRET" in p for p in problems)
    assert check_production(Settings(**good, worker_terra_url="https://terra.ngrok.app", worker_secret="s" * 32)) == []


async def test_status_lists_workers_as_not_configured(client, monkeypatch):
    from icurus.api.routes import public
    from icurus.core.config import Settings

    async def ping(url, headers=None):
        return "working", 0.1

    # Patch settings so all worker URLs appear empty (regardless of .env)
    unconfigured = Settings(_env_file=None)
    monkeypatch.setattr(public, "settings", lambda: unconfigured)
    monkeypatch.setattr(public, "_ping", ping)
    public._status_cache.update(t=0, v=None)
    r = await client.get("/public/status")
    assert r.status_code == 200
    rows = {s["id"]: s for s in r.json()["services"]}
    for wid in ("terra", "helios", "cosmos"):
        assert rows[f"worker.{wid}"]["note"] == "not configured"
    # workers are optional: they never make the core summary worse
    order = {"working": 0, "degraded": 1, "unavailable": 2}
    core = [x["state"] for k, x in rows.items() if k != "models" and not k.startswith("worker.")]
    assert r.json()["worst"] == max(core, key=order.__getitem__)
