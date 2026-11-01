"""WP-02: the research engine tables (ICU-BE-003 §21, Table 37), Regions mirrored as Targets, the
results_unified view, and migration 0007 up and down on a database that already holds data."""

import asyncio
import os
import secrets
from datetime import UTC, datetime, timedelta

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from icurus.db.models import (
    Answer,
    Capability,
    DataCache,
    Finding,
    Intent,
    LlmCall,
    Message,
    RawOutput,
    SelectionTrace,
    Target,
    Task,
    TaskGraph,
    Thread,
    Visual,
    Worker,
)
from icurus.db.session import maker
from icurus.engine.geo import buffer_km
from tests.helpers import signup

NEW_TABLES = {"answers", "intents", "selection_traces", "task_graphs", "tasks", "raw_outputs", "findings", "visuals", "capabilities", "workers", "targets", "llm_calls", "data_cache"}
JOSHIMATH = buffer_km({"type": "Point", "coordinates": [79.5644, 30.555]}, 5)


async def _project(c) -> tuple[str, str]:
    me = await signup(c)
    return me["id"], (await c.post("/projects", json={"name": "Research schema"})).json()["id"]


async def test_one_row_in_every_new_table(client):
    uid, pid = await _project(client)
    async with maker()() as db:
        th = Thread(project_id=pid, owner_id=uid, title="Storm")
        db.add(th)
        await db.flush()
        msg = Message(id=f"{th.id}.m1", thread_id=th.id, seq=1, role="user", text="How strong was the storm on 10 May 2024?")
        db.add(msg)
        await db.flush()
        an = Answer(project_id=pid, thread_id=th.id, message_id=msg.id, mode="base", status="complete", headline="G5, Kp 9", document={"blocks": [], "domain_tags": ["sun"]}, grade="A", created_by=uid)
        db.add(an)
        await db.flush()
        db.add(Intent(answer_id=an.id, intent={"kind": "analytical", "asks": [{"operation": "measure", "measurand": "kp"}]}, model="openai/gpt-oss-120b", tokens=412))
        db.add(SelectionTrace(answer_id=an.id, candidates=[{"id": "c1", "score": 0.82}], choice={"c1": "fits"}, rejected=[]))
        g = TaskGraph(answer_id=an.id, graph={"tasks": [{"id": "t1", "capability": "data.swpc.kp"}]}, budget={"llm_tokens": 6000})
        db.add(g)
        await db.flush()
        tk = Task(graph_id=g.id, capability_id="data.swpc.kp", capability_version="1.0.0", params={}, cache_key="kp:2024-05-10", status="succeeded", host="backend")
        db.add(tk)
        await db.flush()
        db.add(RawOutput(task_id=tk.id, payload={"kp": [9]}, artifact_keys=[], sha256="0" * 64))
        f = Finding(answer_id=an.id, task_id=tk.id, kind="quantity", value={"magnitude": 9, "unit": "1"}, display={"value": "9"}, provenance={"tag": "measured"}, importance=0.9)
        db.add(f)
        await db.flush()
        db.add(Visual(answer_id=an.id, spec={"type": "bar"}, finding_ids=[f.id]))
        db.add(Capability(id=f"data.test.{secrets.token_hex(3)}", version="1.0.0", descriptor={"kind": "data"}, status="planned"))
        db.add(Target(project_id=pid, frame="global", name="Earth", source="intent"))
        db.add(LlmCall(answer_id=an.id, purpose="understand", model="openai/gpt-oss-120b", tokens_in=900, tokens_out=300, latency_ms=850, status="ok"))
        db.add(DataCache(key=f"swpc:kp:{secrets.token_hex(4)}", source="data.swpc.kp", params_hash="ab" * 32, location="cache/kp.json", expires_at=datetime.now(UTC) + timedelta(minutes=5), bytes=2048))
        await db.commit()

        counts = {}
        for t in NEW_TABLES:
            counts[t] = await db.scalar(text(f"SELECT count(*) FROM {t}"))
        assert all(n >= 1 for n in counts.values()), counts
        # the migration seeds the three workers, not configured
        assert {w.id: w.state for w in (await db.scalars(select(Worker))).all()} == {"terra": "not_configured", "helios": "not_configured", "cosmos": "not_configured"}


async def test_enumerations_are_enforced(client):
    uid, pid = await _project(client)
    async with maker()() as db:
        th = Thread(project_id=pid, owner_id=uid)
        db.add(th)
        await db.flush()
        db.add(Answer(project_id=pid, thread_id=th.id, mode="fast", status="queued"))  # fits the column, so only the CHECK rejects it
        with pytest.raises(Exception, match="check constraint"):
            await db.flush()
        await db.rollback()


async def test_regions_are_mirrored_as_earth_targets(client):
    _, pid = await _project(client)
    r = await client.post(f"/projects/{pid}/regions", json={"name": "Joshimath, 5 km buffer", "geometry": JOSHIMATH})
    assert r.status_code == 201
    rid = r.json()["id"]
    async with maker()() as db:
        t = await db.get(Target, rid)
        assert t is not None and t.frame == "earth_geographic" and t.region_id == rid and t.project_id == pid
        assert t.name == "Joshimath, 5 km buffer" and t.geometry["type"] == "Polygon"
    assert (await client.patch(f"/projects/{pid}/regions/{rid}", json={"name": "Joshimath town"})).status_code == 200
    async with maker()() as db:
        assert (await db.get(Target, rid)).name == "Joshimath town"
    assert (await client.delete(f"/projects/{pid}/regions/{rid}")).status_code == 204
    async with maker()() as db:
        assert await db.get(Target, rid) is None
    # the Region API itself is unchanged
    assert [x["id"] for x in (await client.get(f"/projects/{pid}/regions")).json()] == []


async def test_results_unified_lists_results_and_answers(client):
    uid, pid = await _project(client)
    async with maker()() as db:
        th = Thread(project_id=pid, owner_id=uid)
        db.add(th)
        await db.flush()
        db.add(Answer(project_id=pid, thread_id=th.id, mode="mild", status="complete", headline="The sea off Chennai is unusually warm", document={"domain_tags": ["oceans"]}, grade="B"))
        await db.execute(
            text(
                "INSERT INTO results (id, lineage, version, project_id, pipeline_id, title, theme, status, \"values\", checks, reasons, evidence, outputs, execution, demo, created_at, execution_mode) "
                "VALUES (:id, 'rz', 1, :pid, 'pz.v1', 'Vegetation change', 'vegetation', 'complete', '{}', '[]', '{}', '{}', '{}', '{}', false, now(), 'real')"
            ),
            {"id": f"r{secrets.token_hex(3)}.v1", "pid": pid},
        )
        await db.commit()
        rows = (await db.execute(text("SELECT kind, title, mode, grade, domain_tags FROM results_unified WHERE project_id = :p ORDER BY kind"), {"p": pid})).all()
    assert [tuple(r) for r in rows] == [("answer", "The sea off Chennai is unusually warm", "mild", "B", ["oceans"]), ("result", "Vegetation change", None, None, ["land"])]


# ---- migration 0007 up and down on a database that already holds data ----

BACKEND = os.path.join(os.path.dirname(__file__), "..")


def _alembic(url: str, action: str, rev: str) -> None:
    cfg = Config(os.path.join(BACKEND, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND, "migrations"))
    cfg.attributes["url"] = url
    getattr(command, action)(cfg, rev)


async def test_migration_0007_upgrades_and_downgrades_with_existing_data():
    base = make_url(os.environ["ICURUS_DATABASE_URL"])
    name = f"icurus_mig_{secrets.token_hex(3)}"
    admin = create_async_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        async with admin.connect() as c:
            await c.execute(text(f'CREATE DATABASE "{name}"'))
    except Exception as e:  # noqa: BLE001
        await admin.dispose()
        pytest.skip(f"cannot create a scratch database: {e}")
    url = base.set(database=name).render_as_string(hide_password=False)
    eng = create_async_engine(url)
    try:
        await asyncio.to_thread(_alembic, url, "upgrade", "0006")
        geom = '{"type": "Polygon", "coordinates": [[[79.5, 30.5], [79.6, 30.5], [79.6, 30.6], [79.5, 30.5]]]}'
        async with eng.begin() as c:
            await c.execute(text("INSERT INTO users (id, email, name, email_verified, themes, created_at) VALUES ('u1', 'a@b.c', 'A', true, '[]', now())"))
            await c.execute(text("INSERT INTO projects (id, name, description, demo, settings, last_activity, created_at) VALUES ('p1', 'P', '', false, '{}', now(), now())"))
            for rid, deleted in (("g1", None), ("g2", None), ("g3", "now()")):
                await c.execute(text(f"INSERT INTO regions (id, project_id, name, geometry, bbox, area_km2, source, source_detail, created_at, deleted_at) VALUES ('{rid}', 'p1', 'Region {rid}', '{geom}', '[]', 1.0, 'drawn', '', now(), {deleted or 'NULL'})"))
            await c.execute(text("INSERT INTO results (id, lineage, version, project_id, pipeline_id, title, theme, status, \"values\", checks, reasons, evidence, outputs, execution, demo, created_at, execution_mode) VALUES ('r1.v1', 'r1', 1, 'p1', 'p.v1', 'Old', 'vegetation', 'complete', '{}', '[]', '{}', '{}', '{}', '{}', true, now(), 'real')"))

        await asyncio.to_thread(_alembic, url, "upgrade", "0007")
        async with eng.connect() as c:
            assert await c.scalar(text("SELECT version_num FROM alembic_version")) == "0007"
            targets = (await c.execute(text("SELECT id, region_id, frame, name FROM targets ORDER BY id"))).all()
            assert [tuple(t) for t in targets] == [("g1", "g1", "earth_geographic", "Region g1"), ("g2", "g2", "earth_geographic", "Region g2")]
            assert (await c.execute(text("SELECT id, kind FROM results_unified"))).all() == [("r1.v1", "result")]

        await asyncio.to_thread(_alembic, url, "downgrade", "-1")
        async with eng.connect() as c:
            assert await c.scalar(text("SELECT version_num FROM alembic_version")) == "0006"
            left = await c.scalar(text("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public' AND table_name = ANY(:t)"), {"t": list(NEW_TABLES | {"results_unified"})})
            assert left == 0
            assert await c.scalar(text("SELECT count(*) FROM regions")) == 3
            assert await c.scalar(text("SELECT count(*) FROM results")) == 1

        await asyncio.to_thread(_alembic, url, "upgrade", "head")
        async with eng.connect() as c:
            assert await c.scalar(text("SELECT count(*) FROM targets")) == 2
    finally:
        await eng.dispose()
        async with admin.connect() as c:
            await c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await admin.dispose()
