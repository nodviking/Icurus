import os

os.environ.setdefault("ICURUS_DATABASE_URL", os.environ.get("ICURUS_TEST_DATABASE_URL", "postgresql+asyncpg://localhost/icurus_test"))
# The schema fixture below drops the whole database. It only ever runs on a database named *_test,
# whatever the shell or .env says, and tests keep their files out of the configured object store.
_db = os.environ["ICURUS_DATABASE_URL"].rsplit("/", 1)[-1].split("?")[0]
if not _db.endswith("_test"):
    raise SystemExit(f"Refusing to run tests against the database {_db!r}: its schema would be dropped. Use a database whose name ends in _test (ICURUS_TEST_DATABASE_URL), and unset ICURUS_DATABASE_URL in this shell.")
os.environ["ICURUS_STORAGE"] = "local"
os.environ.setdefault("ICURUS_SMTP_PORT", "1")  # no mail server in tests: messages land in mail.outbox
os.environ.setdefault("ICURUS_DATA_DIR", "/tmp/icurus-test-data")
# tests never reach live services configured in .env: no model workers, no language model
for _k in ("ICURUS_WORKER_TERRA_URL", "ICURUS_WORKER_HELIOS_URL", "ICURUS_WORKER_COSMOS_URL", "ICURUS_WORKER_TOKEN", "ICURUS_WORKER_SECRET", "ICURUS_EXCHANGE_ENDPOINT", "ICURUS_EXCHANGE_BUCKET", "ICURUS_EXCHANGE_ACCESS_KEY", "ICURUS_EXCHANGE_SECRET_KEY","GROQ_API_KEY", "OPENAI_API_KEY", "ICURUS_COPERNICUS_MARINE_USERNAME", "ICURUS_COPERNICUS_MARINE_PASSWORD"):
    os.environ[_k] = ""

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from icurus.api.main import app
from icurus.db.session import engine


@pytest.fixture(scope="session", autouse=True)
async def schema():
    async with engine().begin() as c:
        await c.execute(text("DROP SCHEMA public CASCADE"))
        await c.execute(text("CREATE SCHEMA public"))
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "migrations"))
    import asyncio

    await asyncio.to_thread(command.upgrade, cfg, "head")
    yield


@pytest.fixture
def client_factory():
    clients = []

    def make() -> AsyncClient:
        c = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        clients.append(c)
        return c

    yield make


@pytest.fixture
async def client(client_factory):
    return client_factory()


@pytest.fixture
def fake_engine(monkeypatch):
    from icurus.core.storage import store
    from icurus.engine import outputs, run
    from icurus.engine.geo import Grid

    calls = []

    def fake(spec, region, project_id, result_id, pipeline_id, emit, cancel, plan=None, execution_mode="real"):
        calls.append(result_id)
        g = Grid.for_region(region["geometry"], 60)
        key = outputs.write_cog(store(), f"projects/{project_id}/results/{result_id}/change.tif", g, (g.region_mask(region["geometry"])).astype("uint8"), "uint8", nodata=0)
        for i, s in enumerate(spec.steps):
            emit({"type": "step_finished", "step": s.id, "tool": s.tool, "title": s.tool, "index": i, "total": len(spec.steps)})
        layer = {"kind": "result", "title": "Vegetation change, after checks", "key": key, "style": {"type": "classes", "map": "change"}}
        emit({"type": "layer_ready", "layer": layer})
        checks = [{"id": f"CC-{i}", "name": "x", "status": "pass", "reason": "ok", "affected_share": 0, "explained_km2": 0, "mask_key": None, "detail": {}} for i in range(1, 9)]
        return {"values": {"after_checks_km2": 2.7, "before_checks_km2": 4.8, "no_valid_data_km2": 0.1, "region_km2": 78.5}, "checks": checks, "grade": "B", "reasons": {"why_not_a": []}, "evidence": {"data": [{"collection_title": "Sentinel-2 Level-2A", "date": "2022-10-28"}, {"collection_title": "Sentinel-2 Level-2A", "date": "2024-10-07"}]}, "outputs": {"layers": [layer], "slider": {}}, "execution": {"engine": "test"}}

    monkeypatch.setattr(run, "run_pipeline", fake)
    return calls


# ---- recorded data sources for answer tests (WP-07, WP-16) ----

NOW_ANSWERS = __import__("datetime").datetime(2026, 10, 31, 9, 30, tzinfo=__import__("datetime").UTC)


@pytest.fixture
def world(monkeypatch):
    from icurus.core.storage import store
    from icurus.data import base
    from icurus.data.base import Limiter, set_limiter
    from icurus.data.http import set_transport
    from tests.http_fixtures import Routes

    for prefix in ("cache/data/", "cache/tasks/", "reference/series/"):
        store().delete_prefix(prefix)
    monkeypatch.setattr(base, "now", lambda: NOW_ANSWERS)
    set_limiter(Limiter())
    r = Routes()
    r.add("kp.gfz-potsdam.de", "/app/files/Kp_ap_since_1932.txt", "gfz_kp.txt", content_type="text/plain")
    r.add("services.swpc.noaa.gov", "/products/noaa-planetary-k-index.json", "swpc_kp.json")
    r.add("geocoding-api.open-meteo.com", "/v1/search", query={"name": "Joshimath"}, body='{"results": [{"name": "Joshimath", "latitude": 30.555, "longitude": 79.565, "feature_code": "PPL", "country": "India", "admin1": "Uttarakhand"}]}')
    r.add("geocoding-api.open-meteo.com", "/v1/search", "openmeteo_geocode_springfield.json", query={"name": "Springfield"})
    r.add("geocoding-api.open-meteo.com", "/v1/search", query={"name": "Chennai"}, body='{"results": [{"name": "Chennai", "latitude": 13.08, "longitude": 80.27, "feature_code": "PPLA", "country": "India", "admin1": "Tamil Nadu"}]}')
    r.add("earthquake.usgs.gov", "/fdsnws/event/1/query", "usgs_2020.json", query={"starttime": "2020-01-01T00:00:00"})
    r.add("earthquake.usgs.gov", "/fdsnws/event/1/query", "usgs_2021.json", query={"starttime": "2021-01-01T00:00:00"})
    r.add("earthquake.usgs.gov", "/fdsnws/event/1/query", body='{"type": "FeatureCollection", "features": []}')
    r.add("cds.unistra.fr", "/cgi-bin/nph-sesame/-oxp/SNV", "sesame_ngc1300.xml", content_type="text/xml")
    set_transport(r.transport())
    yield r
    set_transport(None)
    set_limiter(None)


