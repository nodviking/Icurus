"""Rows for reproducibility (spec p. 60): the task graph, one `tasks` row per executed task and
its raw output in full with a SHA-256. The plan-local task id ("t1") is kept in `timings.plan_task`."""

from __future__ import annotations

import hashlib
import json

from icurus.db.models import RawOutput, Task
from icurus.db.models import TaskGraph as TaskGraphRow
from icurus.db.session import maker
from icurus.execution.executor import TaskResult
from icurus.planning.compiler import TaskGraph


async def save_graph(answer_id: str, graph: TaskGraph, status: str = "running") -> str:
    async with maker()() as db:
        row = TaskGraphRow(answer_id=answer_id, graph=graph.as_json(), budget=graph.budget, status=status)
        db.add(row)
        await db.commit()
        return row.id


def recorder(graph_row_id: str):
    async def record(r: TaskResult) -> None:
        async with maker()() as db:
            t = Task(graph_id=graph_row_id, capability_id=r.task.capability, capability_version=r.task.version, params=json.loads(json.dumps(r.task.params, default=str)), cache_key=r.cache_key or "none", status=r.status, host=r.task.host, timings={**r.timings, "plan_task": r.task.id, "cached": r.from_cache}, error=r.error)
            db.add(t)
            await db.flush()
            if r.output is not None:
                blob = json.dumps(r.output, sort_keys=True, default=str)
                db.add(RawOutput(task_id=t.id, payload=json.loads(blob), artifact_keys=r.output.get("artifacts", []) if isinstance(r.output.get("artifacts"), list) else [], sha256=hashlib.sha256(blob.encode()).hexdigest()))
            await db.commit()

    return record
