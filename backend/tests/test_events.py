"""WP-09: the Table 18 events reach the Project WebSocket in order, and a private Thread's events
reach only its owner (ICU-BE-003 p. 36). The real WebSocket route runs with a stand-in socket in
the test's event loop."""

import asyncio
import json

import pytest

from icurus.api.deps import COOKIE
from icurus.api.routes.events import events as ws_route
from icurus.core.events import broker
from icurus.db.models import Membership
from icurus.db.session import maker
from icurus.execution.events import EVENTS, AnswerEvents, worker_state
from tests.helpers import signup


class FakeSocket:
    def __init__(self, cookie: str):
        self.cookies = {COOKIE: cookie}
        self.query_params = {}
        self.sent: list[dict] = []
        self.closed: int | None = None
        self._bye = asyncio.Event()

    async def accept(self):
        pass

    async def close(self, code=1000):
        self.closed = code

    async def receive_text(self):
        await self._bye.wait()
        from fastapi import WebSocketDisconnect

        raise WebSocketDisconnect

    async def send_text(self, text):
        self.sent.append(json.loads(text))

    def leave(self):
        self._bye.set()


async def _member(client_factory):
    a, b = client_factory(), client_factory()
    owner = await signup(a, "Ananya Sharma")
    other = await signup(b, "Ravi Kumar")
    pid = (await a.post("/projects", json={"name": "Events"})).json()["id"]
    async with maker()() as db:
        db.add(Membership(project_id=pid, user_id=other["id"], role="editor"))
        await db.commit()
    return pid, owner, other, a.cookies.get(COOKIE), b.cookies.get(COOKIE)


async def _until(cond, timeout=5.0):
    for _ in range(int(timeout / 0.01)):
        if cond():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("timed out")


async def test_a_scripted_base_answer_streams_its_events_in_order(client_factory):
    broker.bind(asyncio.get_running_loop())
    pid, owner, _other, c_owner, c_other = await _member(client_factory)
    mine, theirs = FakeSocket(c_owner), FakeSocket(c_other)
    tasks = [asyncio.create_task(ws_route(mine, pid)), asyncio.create_task(ws_route(theirs, pid))]
    await _until(lambda: len(broker.subs.get(pid, ())) == 2)
    ev = AnswerEvents(pid, "an_1", thread_id="th_1", private_to=owner["id"])
    ev.publish("intent_ready", summary="Kp on 10 May 2024", assumptions=["The UTC day"])
    ev.publish("plan_ready", plan={"tasks": [{"id": "t1", "capability": "data.swpc.kp"}]}, budget={"llm_tokens": 6000}, reasons={"c1": "Measured Kp"}, cost={"gpu_seconds": 0}, time_s=10)
    ev.executor_emit({"type": "task_started", "task_id": "t1", "title": "Planetary Kp index", "kind": "data", "host": "backend"})
    ev.executor_emit({"type": "task_finished", "task_id": "t1", "title": "Planetary Kp index", "host": "backend", "seconds": 0.4})
    ev.publish("finding_ready", finding_id="f_1", headline="Kp reached 9")
    ev.publish("visual_ready", visual_id="v_1")
    for part in ("The storm reached ", "G5 (extreme)."):
        ev.publish("answer_delta", section="answer", text=part)
    ev.publish("answer_ready")
    worker_state(pid, "terra", "offline")
    await _until(lambda: any(e["type"] == "worker_state" for e in mine.sent) and any(e["type"] == "worker_state" for e in theirs.sent))
    mine.leave()
    theirs.leave()
    await asyncio.gather(*tasks)
    got = [e["type"] for e in mine.sent if e["type"] not in ("presence", "ping")]
    assert got == ["intent_ready", "plan_ready", "task_started", "task_finished", "finding_ready", "visual_ready", "answer_delta", "answer_delta", "answer_ready", "worker_state"]
    assert all(e["answer_id"] == "an_1" for e in mine.sent if e["type"] in EVENTS and e["type"] != "worker_state")
    # the other member sees only the Project-wide worker state, not the private Thread
    assert [e["type"] for e in theirs.sent if e["type"] not in ("presence", "ping")] == ["worker_state"]


def test_only_table_18_events_with_their_fields():
    ev = AnswerEvents("p", "a")
    with pytest.raises(ValueError, match="Table 18"):
        ev.publish("answer_progress")
    with pytest.raises(ValueError, match="needs"):
        ev.publish("finding_ready", finding_id="f")
    assert set(EVENTS) == {"intent_ready", "plan_ready", "task_started", "task_progress", "task_finished", "task_failed", "worker_state", "finding_ready", "visual_ready", "answer_delta", "answer_ready", "answer_failed"}


async def test_non_members_are_refused(client_factory):
    broker.bind(asyncio.get_running_loop())
    a = client_factory()
    await signup(a)
    pid = (await a.post("/projects", json={"name": "Closed"})).json()["id"]
    s = FakeSocket("not-a-session")
    await ws_route(s, pid)
    assert s.closed == 4403 and s.sent == []
