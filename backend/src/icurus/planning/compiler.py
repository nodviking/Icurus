"""The task graph compiler (spec p. 35 §10.1): chosen chains become a typed DAG. Every edge carries
a data kind and a graph whose producer and consumer kinds do not match is refused. Identical
source tasks are merged so data is fetched once."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from icurus.capabilities.descriptor import CapabilityDescriptor
from icurus.capabilities.graph import Chain, Node
from icurus.capabilities.registry import Registry
from icurus.conversation.modes import Mode
from icurus.core.ids import short_id
from icurus.understand.timeparse import Interval

# defaults an ask does not state (G-27): written as assumptions in the plan
DEFAULT_PARAMS: dict[str, dict[str, Any]] = {
    "algo.threshold_events|heatwave": {"variable": "temperature_2m_max", "threshold": 40.0, "min_samples": 3},
    "algo.threshold_events|extreme_event": {"threshold": 0.0, "min_samples": 1},
    "algo.sen_slope": {"per": "decade"},
    "algo.anomaly": {"baseline": [1991, 2020]},
}
ASSUMPTIONS: dict[str, str] = {
    "algo.threshold_events|heatwave": "A heatwave day is a day with a maximum temperature of 40 °C or more, three or more days in a row (the IMD plains criterion)",
    "algo.anomaly": "Baseline 1991 to 2020",
    "algo.storm_rank": "Ranked against the Kp record since 1932 (GFZ Potsdam)",
}
BASELINE = Interval(datetime(1991, 1, 1, tzinfo=UTC), datetime(2021, 1, 1, tzinfo=UTC), "1991 to 2020")


def record_interval() -> Interval:
    return Interval(datetime(1932, 1, 1, tzinfo=UTC), datetime.now(UTC), "since 1932")


class CompileError(ValueError):
    pass


@dataclass
class TaskSpec:
    id: str
    capability: str
    version: str
    params: dict[str, Any]
    inputs: dict[str, str] = field(default_factory=dict)  # port name -> "tN.out"
    kinds: dict[str, str] = field(default_factory=dict)  # port name -> data kind on the edge
    ask_index: int | None = None
    host: str = "backend"

    def as_json(self) -> dict[str, Any]:
        d = {"id": self.id, "capability": self.capability, "params": self.params}
        if self.inputs:
            d["inputs"] = self.inputs
        return d


@dataclass
class TaskGraph:
    plan_id: str
    mode: str
    tasks: list[TaskSpec]
    budget: dict[str, Any]
    assumptions: list[str]
    roots: dict[int, str]  # ask index -> task id whose output answers it

    def as_json(self) -> dict[str, Any]:
        return {"plan_id": self.plan_id, "mode": self.mode, "tasks": [t.as_json() for t in self.tasks], "budget": self.budget, "assumptions": self.assumptions}

    def by_id(self) -> dict[str, TaskSpec]:
        return {t.id: t for t in self.tasks}


def source_params(target: dict | None, interval: Interval | None) -> dict[str, Any]:
    p: dict[str, Any] = {}
    if target is not None:
        p["target"] = {k: target.get(k) for k in ("name", "frame", "geometry", "coordinates", "region_id") if target.get(k) is not None}
    if interval is not None:
        p["interval"] = [interval.start.isoformat(), interval.end.isoformat()]
    return p


def _key(cap: str, params: dict, inputs: dict) -> str:
    return hashlib.sha256(json.dumps([cap, params, inputs], sort_keys=True, default=str).encode()).hexdigest()


class Compiler:
    def __init__(self, registry: Registry) -> None:
        self.registry = registry
        self.tasks: list[TaskSpec] = []
        self.seen: dict[str, str] = {}
        self.assumptions: list[str] = []

    def _add(self, cap: CapabilityDescriptor, params: dict, inputs: dict, kinds: dict, ask_index: int | None) -> str:
        k = _key(cap.id, params, inputs)
        if k in self.seen:  # merge shared tasks
            return self.seen[k]
        tid = f"t{len(self.tasks) + 1}"
        self.tasks.append(TaskSpec(tid, cap.id, cap.version, params, inputs, kinds, ask_index, cap.host.worker))
        self.seen[k] = tid
        return tid

    def node(self, n: Node, ask_index: int, obj: str | None, target: dict | None, interval: Interval | None) -> str:
        cap = n.cap
        ports = [p for p in cap.consumes if not p.optional and p.kind != "target"]
        inputs: dict[str, str] = {}
        kinds: dict[str, str] = {}
        for i, (port, child) in enumerate(zip(ports, n.inputs, strict=True)):
            made = child.cap.produced_kinds() & set(port.kinds())
            if not made:
                raise CompileError(f"{child.cap.id} makes {sorted(child.cap.produced_kinds())}, {cap.id} needs {port.kinds()}")
            name = "in" if i == 0 else f"in{i + 1}"
            inputs[name] = self.node(child, ask_index, obj, target, interval) + ".out"
            kinds[name] = min(made)
        params: dict[str, Any] = {}
        if cap.kind in ("data", "composite") or any(p.kind == "target" for p in cap.consumes):
            params |= source_params(target, interval)
        if cap.id == "algo.land.change_quantification":  # the land engine reads the place, the dates and the theme itself (WP-12)
            params |= source_params(target, interval) | {"object": obj}
        params |= DEFAULT_PARAMS.get(f"{cap.id}|{obj}", DEFAULT_PARAMS.get(cap.id, {}))
        for key in (f"{cap.id}|{obj}", cap.id):
            if key in ASSUMPTIONS and ASSUMPTIONS[key] not in self.assumptions:
                self.assumptions.append(ASSUMPTIONS[key])
        # auxiliary inputs the formulas need: the baseline period, the record to rank against
        if cap.id == "algo.anomaly" and n.inputs and n.inputs[0].cap.kind == "data":
            src = n.inputs[0].cap
            inputs["baseline"] = self._add(src, source_params(target, BASELINE), {}, {}, ask_index) + ".out"
            kinds["baseline"] = kinds["in"]
        if cap.id == "algo.storm_rank" and n.inputs and n.inputs[0].cap.id == "data.swpc.kp":
            inputs["record"] = self._add(n.inputs[0].cap, source_params(None, record_interval()), {}, {}, ask_index) + ".out"
            kinds["record"] = "index_series"
        return self._add(cap, params, inputs, kinds, ask_index)


def compile_graph(chains: dict[int, Chain], context_chains: list[Chain], asks: list, targets: dict[int, dict | None], intervals: dict[int, Interval | None], mode: Mode, registry: Registry, assumptions: list[str] | None = None) -> TaskGraph:
    c = Compiler(registry)
    roots: dict[int, str] = {}
    for i, chain in sorted(chains.items()):
        roots[i] = c.node(chain.root, i, asks[i].object if i < len(asks) else None, targets.get(i), intervals.get(i))
    for chain in context_chains:
        i = chain.ask_index
        c.node(chain.root, i, asks[i].object if i < len(asks) else None, targets.get(i), intervals.get(i))
    budget = {"llm_tokens": mode.llm_tokens, "wall_s": mode.wall_hard_s, "model_calls": mode.model_calls}
    models = sum(1 for t in c.tasks if registry.by_id(t.capability).kind == "model")
    if models > mode.model_calls:
        raise CompileError(f"the plan needs {models} specialist model calls; {mode.name} allows {mode.model_calls}")
    return TaskGraph(short_id("pl_", 6), mode.name, c.tasks, budget, (assumptions or []) + c.assumptions, roots)
