"""WP-08: task graph compiler and executor (ICU-BE-003 §10): typed DAGs with merged sources,
concurrency, the content cache with the project in the key (Q-5), retries, timeouts, partial
answers, cancellation, fallbacks, and the tasks and raw_outputs rows."""

import asyncio
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import select as sql_select

from icurus.capabilities.descriptor import CapabilityDescriptor
from icurus.capabilities.graph import Chain, Node
from icurus.capabilities.registry import Registry, registry
from icurus.capabilities.select import Context, select
from icurus.conversation.modes import mode
from icurus.core.storage import store
from icurus.data import base
from icurus.data.base import Limiter, set_limiter
from icurus.data.http import set_transport
from icurus.db.models import Answer, RawOutput, Task, Thread
from icurus.db.session import maker
from icurus.engine.errors import EngineError
from icurus.execution.answer import execute_answer
from icurus.execution.executor import Executor
from icurus.execution.jobs import runs_inline
from icurus.execution.record import recorder, save_graph
from icurus.execution.runners import Runners
from icurus.planning.compiler import CompileError, compile_graph
from icurus.understand.extract import normalise
from icurus.understand.schema import ResearchIntent
from icurus.understand.timeparse import parse
from tests.helpers import signup
from tests.http_fixtures import Routes

EX = json.loads((Path(__file__).parent / "fixtures" / "llm" / "understand_examples.json").read_text())
NOW = datetime(2026, 10, 31, 9, 30, tzinfo=UTC)


def cap(cid: str, kind: str = "data", consumes=(), produces="index_series", p95: float = 5, op: str = "retrieve", measurands=("kp",)) -> CapabilityDescriptor:
    return CapabilityDescriptor(id=cid, kind=kind, operation=op, title=cid, summary=cid, consumes=[{"kind": k} for k in consumes], produces=[{"kind": produces}], measurands=list(measurands), frames=["global"], latency_s={"p50": p95 / 2, "p95": p95}, provenance_tag="measured" if kind == "data" else "derived", status="implemented", licence="x")


def toy_registry() -> Registry:
    return Registry([cap("data.a"), cap("data.b"), cap("algo.sum", "algorithm", ("index_series", "index_series"), "scalar", op="measure", measurands=("index_value",)), cap("algo.slow", "algorithm", ("index_series",), "scalar", p95=0.05, op="measure", measurands=("index_value",))])


def graph_for(reg: Registry, root: Node, ask=0):
    intent = ResearchIntent.model_validate({**EX["3_storm"], "asks": [{"operation": "measure", "measurand": "kp", "object": None, "sub_question": None}]})
    return compile_graph({ask: Chain(ask, root)}, [], intent.asks, {}, {}, mode("mild"), reg)


@pytest.fixture(autouse=True)
def clean():
    store().delete_prefix("cache/tasks/")


class FakeRunner:
    def __init__(self, delays=None, fail=None, transient_once=None):
        self.calls: list[tuple[str, float]] = []
        self.delays, self.fail, self.transient_once = delays or {}, fail or set(), set(transient_once or ())
        self.active = 0
        self.max_active = 0

    async def __call__(self, t, inputs):
        self.calls.append((t.capability, time.monotonic()))
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            await asyncio.sleep(self.delays.get(t.capability, 0))
            if t.capability in self.transient_once:
                self.transient_once.discard(t.capability)
                raise EngineError("provider_busy", "busy")
            if t.capability in self.fail:
                raise EngineError("input_unavailable", f"{t.capability} is down")
            return {"quantities": {"x": {"value": len(inputs), "unit": "1"}}, "from": t.capability}
        finally:
            self.active -= 1


async def test_compile_types_and_merges_shared_sources():
    reg = toy_registry()
    a = Node(reg.by_id("data.a"))
    root = Node(reg.by_id("algo.sum"), (a, a))
    g = graph_for(reg, root)
    assert [t.capability for t in g.tasks] == ["data.a", "algo.sum"]  # fetched once
    assert g.tasks[1].inputs == {"in": "t1.out", "in2": "t1.out"} and g.tasks[1].kinds == {"in": "index_series", "in2": "index_series"}
    assert g.roots == {0: "t2"} and g.as_json()["budget"]["wall_s"] == 120
    bad = Node(reg.by_id("algo.slow"), (Node(cap("data.c", produces="scalar")),))
    with pytest.raises(CompileError, match="needs"):
        graph_for(Registry([*reg, cap("data.c", produces="scalar")]), bad)


async def test_independent_data_tasks_run_concurrently():
    reg = toy_registry()
    g = graph_for(reg, Node(reg.by_id("algo.sum"), (Node(reg.by_id("data.a")), Node(reg.by_id("data.b")))))
    r = FakeRunner({"data.a": 0.2, "data.b": 0.2})
    t0 = time.monotonic()
    run = await Executor(reg, r, "p1").run(g)
    assert time.monotonic() - t0 < 0.35 and r.max_active == 2
    assert run.answered(0)


async def test_second_identical_question_hits_the_cache_but_not_across_projects():
    reg = toy_registry()
    g = graph_for(reg, Node(reg.by_id("algo.slow"), (Node(reg.by_id("data.a")),)))
    r = FakeRunner()
    await Executor(reg, r, "p1").run(g)
    again = await Executor(reg, r, "p1").run(graph_for(reg, Node(reg.by_id("algo.slow"), (Node(reg.by_id("data.a")),))))
    assert len(r.calls) == 2 and all(x.from_cache for x in again.results.values())
    other = await Executor(reg, r, "p_demo").run(g)  # Q-5: another Project never reads these outputs
    assert len(r.calls) == 4 and not any(x.from_cache for x in other.results.values())
    await Executor(reg, r, "p1", data_version="2").run(g)
    assert len(r.calls) == 6


async def test_a_failed_task_gives_a_partial_answer_with_a_named_gap():
    reg = toy_registry()
    intent = ResearchIntent.model_validate({**EX["3_storm"], "asks": [{"operation": "measure", "measurand": "kp", "object": None, "sub_question": None}] * 2})
    chains = {0: Chain(0, Node(reg.by_id("algo.slow"), (Node(reg.by_id("data.a")),))), 1: Chain(1, Node(reg.by_id("data.b")))}
    g = compile_graph(chains, [], intent.asks, {}, {}, mode("mild"), reg)
    run = await Executor(reg, FakeRunner(fail={"data.a"}), "p1").run(g)
    assert run.answered(1) and not run.answered(0)
    assert run.results["t1"].status == "failed" and run.results["t2"].status == "skipped"
    assert run.gaps()[0].startswith("data.a (t1): data.a is down")


async def test_transient_errors_retry_once_and_slow_tasks_time_out():
    reg = toy_registry()
    slept = []

    async def nap(s):
        slept.append(s)

    g = graph_for(reg, Node(reg.by_id("data.a")))
    run = await Executor(reg, FakeRunner(transient_once={"data.a"}), "p1", sleep=nap).run(g)
    assert run.results["t1"].status == "succeeded" and run.results["t1"].timings["attempts"] == 2 and slept
    g2 = graph_for(reg, Node(reg.by_id("algo.slow"), (Node(reg.by_id("data.b")),)))
    run2 = await Executor(reg, FakeRunner({"algo.slow": 0.5}), "p1", sleep=nap).run(g2)  # p95 0.05 s: timeout 0.1 s
    assert run2.results["t2"].status == "failed" and run2.results["t2"].error["code"] == "deadline_exceeded"


async def test_cancel_keeps_finished_results():
    reg = toy_registry()
    g = graph_for(reg, Node(reg.by_id("algo.sum"), (Node(reg.by_id("data.a")), Node(reg.by_id("data.b")))))
    stop = asyncio.Event()
    events = []
    ex = Executor(reg, FakeRunner({"data.a": 0.0, "data.b": 5.0}), "p1", cancel=stop, emit=events.append)

    async def later():
        await asyncio.sleep(0.1)
        stop.set()

    run, _ = await asyncio.gather(ex.run(g), later())
    st = {t: r.status for t, r in run.results.items()}
    assert st == {"t1": "succeeded", "t2": "cancelled", "t3": "cancelled"}  # pending tasks stop
    assert run.results["t1"].output["from"] == "data.a"
    assert [e["type"] for e in events].count("task_started") == 2


async def test_fallback_to_the_next_ranked_chain():
    intent = normalise(ResearchIntent.model_validate(EX["8_delhi"]))
    ctx = [Context("earth_geographic", parse(intent.time, NOW), 50, now=NOW) for _ in intent.asks]
    sel = await select(intent, mode("mild"), registry(), ctx)
    first = sel.choice[0].root.cap.id
    r = FakeRunner(fail={first})
    out = await execute_answer(sel, mode("mild"), registry(), Executor(registry(), r, "p1"), {0: {"name": "Delhi", "coordinates": {"lat": 28.6, "lon": 77.2}}, 1: {"name": "Delhi", "coordinates": {"lat": 28.6, "lon": 77.2}}}, {0: ctx[0].interval, 1: ctx[1].interval})
    assert 0 in out.answered and out.answered[0] is not out.runs[0]
    assert out.answered[0].graph.tasks[-1].capability != first


async def test_real_runners_answer_the_storm_question(monkeypatch):
    store().delete_prefix("cache/data/")
    store().delete_prefix("reference/series/")
    monkeypatch.setattr(base, "now", lambda: NOW)
    set_limiter(Limiter())
    routes = Routes().add("kp.gfz-potsdam.de", "/app/files/Kp_ap_since_1932.txt", "gfz_kp.txt", content_type="text/plain")
    routes.add("services.swpc.noaa.gov", "/products/noaa-planetary-k-index.json", "swpc_kp.json")  # the record reaches today
    set_transport(routes.transport())
    try:
        intent = normalise(ResearchIntent.model_validate(EX["3_storm"]))
        intent = intent.model_copy(update={"asks": [*intent.asks, intent.asks[0].model_copy(update={"operation": "compare"})]})
        ctx = [Context("global", parse(intent.time, NOW), None, now=NOW) for _ in intent.asks]
        sel = await select(intent, mode("base"), registry(), ctx)
        assert sel.choice[2].root.signature() == "algo.storm_rank(data.swpc.kp)"
        out = await execute_answer(sel, mode("base"), registry(), Executor(registry(), Runners(registry()), "p1"), {}, {i: c.interval for i, c in enumerate(ctx)})
        g = out.graphs[0]
        assert [t.capability for t in g.tasks].count("data.swpc.kp") == 2  # the storm window, and the record for ranking
        run = out.runs[0]
        scales = run.results[g.roots[1]].output
        assert scales["quantities"]["scale"]["value"] == "G5"
        rank = run.results[g.roots[2]].output
        assert rank["quantities"]["rank"]["value"] == 1
        assert "Ranked against the Kp record since 1932 (GFZ Potsdam)" in g.assumptions
    finally:
        set_transport(None)
        set_limiter(None)


async def test_unwired_capabilities_fail_cleanly():
    reg = registry()
    land = reg.by_id("algo.land.change_quantification")
    with pytest.raises(EngineError, match="land engine"):
        await Runners(reg)(type("T", (), {"capability": land.id, "params": {}})(), {})


async def test_tasks_and_raw_outputs_are_recorded(client):
    me = await signup(client)
    pid = (await client.post("/projects", json={"name": "Runs"})).json()["id"]
    async with maker()() as db:
        th = Thread(project_id=pid, owner_id=me["id"])
        db.add(th)
        await db.flush()
        an = Answer(project_id=pid, thread_id=th.id, mode="mild", status="running")
        db.add(an)
        await db.commit()
        aid = an.id
    reg = toy_registry()
    g = graph_for(reg, Node(reg.by_id("algo.slow"), (Node(reg.by_id("data.a")),)))
    gid = await save_graph(aid, g)
    await Executor(reg, FakeRunner(), pid, record=recorder(gid)).run(g)
    async with maker()() as db:
        tasks = (await db.scalars(sql_select(Task).where(Task.graph_id == gid))).all()
        raws = (await db.scalars(sql_select(RawOutput).where(RawOutput.task_id.in_([t.id for t in tasks])))).all()
    assert sorted(t.timings["plan_task"] for t in tasks) == ["t1", "t2"] and all(t.status == "succeeded" for t in tasks)
    assert len(raws) == 2 and all(len(r.sha256) == 64 for r in raws)


def test_where_answers_run():
    reg = toy_registry()
    g = graph_for(reg, Node(reg.by_id("algo.slow"), (Node(reg.by_id("data.a")),)))
    g.mode = "base"
    assert runs_inline(g, reg, cached={"t1"}) and not runs_inline(g, reg, cached=set())
    g.mode = "deep"
    assert not runs_inline(g, reg, cached={"t1"})
