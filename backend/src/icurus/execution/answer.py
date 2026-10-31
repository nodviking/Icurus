"""Running an answer's plan with fallbacks (spec p. 35 §10.2): when an ask's chain fails, the next
ranked chain for the same ask runs if the mode's wall-clock budget allows; otherwise the ask is
unavailable and the answer says so (N-04). Findings of finished tasks are always kept."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from icurus.capabilities.registry import Registry
from icurus.capabilities.select import Selection
from icurus.conversation.modes import Mode
from icurus.execution.executor import Executor, Run
from icurus.planning.compiler import TaskGraph, compile_graph
from icurus.understand.timeparse import Interval


@dataclass
class Outcome:
    runs: list[Run]
    answered: dict[int, Run]
    unavailable: dict[int, str]
    graphs: list[TaskGraph] = field(default_factory=list)


async def execute_answer(sel: Selection, mode: Mode, registry: Registry, executor: Executor, targets: dict[int, dict | None], intervals: dict[int, Interval | None], assumptions: list[str] | None = None) -> Outcome:
    t0 = time.monotonic()
    graph = compile_graph(sel.choice, sel.context_chains, sel.intent.asks, targets, intervals, mode, registry, assumptions)
    first = await executor.run(graph)
    out = Outcome([first], {}, {}, [graph])
    for i, chain in sel.choice.items():
        if first.answered(i):
            out.answered[i] = first
            continue
        reason = "; ".join(first.gaps()) or "the plan did not finish"
        for alt in sel.shortlist.get(i, []):
            if alt is chain or executor.cancel.is_set():
                continue
            if time.monotonic() - t0 + alt.root.p95() > mode.wall_hard_s:
                reason += "; no time left in the budget for another source"
                break
            g = compile_graph({i: alt}, [], sel.intent.asks, targets, intervals, mode, registry)
            run = await executor.run(g)
            out.runs.append(run)
            out.graphs.append(g)
            if run.answered(i):
                out.answered[i] = run
                break
            reason = "; ".join(run.gaps())
        if i not in out.answered:
            out.unavailable[i] = reason
    return out
