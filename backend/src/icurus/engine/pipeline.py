"""Tools, Pipelines and the executor (ICU-VIS-001 §5.3, §9.1).

A Pipeline is an ordered list of Tool steps. Each step reads named values from the run's workspace
and writes named values back, which makes the order a topological order of the step graph.

- Tools are registered with a contract: id, version, typed inputs and outputs, a parameter schema,
  a plain-language title template, determinism and cost (§9.1).
- `validate` enforces R-2: only registered Tools, every parameter passes its schema, every input is
  produced by an earlier step.
- The executor caches each step's outputs by the hash of its Tool version, parameters and input
  hashes (§5.3), so a re-run after a small edit recomputes only the steps downstream of it.
"""

from __future__ import annotations

import hashlib
import json
import logging
import pickle
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from icurus.engine.errors import Cancelled, EngineError
from icurus.engine.version import ENGINE_VERSION

log = logging.getLogger("icurus.engine")


class NoParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


@dataclass
class ToolSpec:
    id: str
    name: str
    group: str  # Find | Prepare | Measure | Terrain | Model | Check | Present
    summary: str
    title: str  # template, formatted with the step's params
    params: type[BaseModel] = NoParams
    inputs: dict[str, str] = field(default_factory=dict)  # name -> type
    outputs: dict[str, str] = field(default_factory=dict)
    optional: tuple[str, ...] = ()
    version: str = "1.0.0"
    deterministic: bool = True
    cost_units: float = 0.1
    seconds: float = 1.0
    available: bool = True
    unavailable_reason: str = ""
    cacheable: bool = True
    domain: dict | None = None
    fn: Callable | None = None

    def describe(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "group": self.group,
            "summary": self.summary,
            "version": self.version,
            "inputs": self.inputs,
            "outputs": self.outputs,
            "params": self.params.model_json_schema(),
            "deterministic": self.deterministic,
            "available": self.available,
            "unavailable_reason": self.unavailable_reason or None,
        }


REGISTRY: dict[str, ToolSpec] = {}


def tool(spec: ToolSpec):
    def deco(fn):
        spec.fn = fn
        REGISTRY[spec.id] = spec
        return fn

    return deco


def declare(spec: ToolSpec) -> None:
    """A Tool that is registered but cannot run in this deployment (for example no GPU worker)."""
    REGISTRY[spec.id] = spec


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    tool: str
    params: dict[str, Any] = Field(default_factory=dict)
    inputs: dict[str, str] = Field(default_factory=dict)  # tool input name -> workspace key
    outputs: dict[str, str] = Field(default_factory=dict)  # tool output name -> workspace key
    #: which plain-language plan line this step belongs to (plan review groups steps)
    group: int = 0


class PipelineSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    steps: list[Step]
    #: initial workspace values supplied by the run (region, periods, ...)
    given: list[str] = Field(default_factory=lambda: ["region"])
    #: the six or so plain-language lines shown in plan review
    summary: list[str] = Field(default_factory=list)
    checks: list[str] = Field(default_factory=list)
    outputs: list[str] = Field(default_factory=list)


def step_title(step: Step) -> str:
    spec = REGISTRY.get(step.tool)
    if not spec:
        return step.tool
    try:
        return spec.title.format(**{**_defaults(spec), **step.params})
    except (KeyError, IndexError, ValueError):
        return spec.name


def _defaults(spec: ToolSpec) -> dict:
    out = {}
    for k, f in spec.params.model_fields.items():
        v = f.get_default(call_default_factory=True)
        if v is not None:
            out[k] = v
    return out


class PlanInvalid(EngineError):
    def __init__(self, problems: list[dict]):
        super().__init__("plan_invalid", "The plan does not pass validation.", recovery="Change the highlighted step, or ask again.")
        self.problems = problems


def validate(spec: PipelineSpec) -> list[dict]:
    """R-2: returns the list of problems (empty when valid). Never executes anything."""
    problems: list[dict] = []
    produced = set(spec.given)
    types: dict[str, str] = {"region": "region"}
    ids = set()
    for s in spec.steps:
        if s.id in ids:
            problems.append({"step": s.id, "message": "Duplicate step id."})
        ids.add(s.id)
        t = REGISTRY.get(s.tool)
        if not t:
            problems.append({"step": s.id, "message": f"Unknown Tool {s.tool}."})
            continue
        if not t.available:
            problems.append({"step": s.id, "message": f"{t.name} is unavailable: {t.unavailable_reason}"})
        elif t.fn is None:
            problems.append({"step": s.id, "message": f"{t.name} cannot be used as a step on its own in this release."})
        try:
            t.params.model_validate(s.params)
        except ValidationError as e:
            for err in e.errors():
                problems.append({"step": s.id, "field": ".".join(str(x) for x in err["loc"]), "message": err["msg"]})
        for name in t.inputs:
            key = s.inputs.get(name)
            if key is None and name in t.optional:
                continue
            if key is None:
                problems.append({"step": s.id, "message": f"Input '{name}' is not connected."})
            elif key not in produced:
                problems.append({"step": s.id, "message": f"Input '{name}' needs '{key}', which no earlier step produces."})
            elif types.get(key) and not compatible(types[key], t.inputs[name]):
                problems.append({"step": s.id, "field": name, "type_mismatch": True, "message": f"{t.name} needs {TYPE_WORDS.get(t.inputs[name], t.inputs[name])} as '{name}', but the earlier step gives {TYPE_WORDS.get(types[key], types[key])}.", "compatible": compatible_tools(t.inputs[name])})
        for name in s.inputs:
            if name not in t.inputs:
                problems.append({"step": s.id, "message": f"{t.name} has no input '{name}'."})
        for name, typ in t.outputs.items():
            produced.add(s.outputs.get(name, name))
            types[s.outputs.get(name, name)] = typ
    return problems


TYPE_WORDS = {"raster": "a single raster", "mask": "a mask", "stack": "a raster stack (bands)", "scene_list": "a list of scenes", "scene": "a chosen scene", "grid": "the analysis grid", "terrain": "terrain layers", "change_state": "the measured change", "region": "a Region", "sun": "sun positions", "masks": "class masks", "number": "a number", "outputs": "published layers", "slider": "a before and after pair", "classes": "class labels"}


def compatible(have: str, want: str) -> bool:
    return have == want or (have == "mask" and want == "raster")


def compatible_tools(want: str) -> list[str]:
    return [f"{t.id} {t.name}" for t in REGISTRY.values() if t.fn and t.available and want in t.outputs.values()][:4]


# ---------- execution ----------


@dataclass
class RunContext:
    """What a running step can see and do."""

    project_id: str
    result_id: str
    workspace: dict[str, Any]
    emit: Callable[[dict], None] = lambda e: None
    cancel_event: threading.Event = field(default_factory=threading.Event)
    #: Evidence collected as the run proceeds (Data, Method notes, Models)
    evidence: dict = field(default_factory=lambda: {"data": [], "notes": [], "models": [], "harmonisation": []})
    layers: list[dict] = field(default_factory=list)
    cache: Any = None  # object with get(key) / put(key, value)
    execution_mode: str = "real"

    def check_cancelled(self) -> None:
        if self.cancel_event.is_set():
            raise Cancelled()

    def layer(self, layer: dict) -> None:
        """A partial layer is ready: the stage fills in as the run proceeds (§5.3)."""
        self.layers.append(layer)
        self.emit({"type": "layer_ready", "layer": layer})


def value_hash(v: Any) -> str:
    try:
        raw = json.dumps(v, sort_keys=True, default=str).encode()
    except TypeError:
        raw = pickle.dumps(v)
    return hashlib.sha256(raw).hexdigest()[:24]




def step_hash(
    step: Step,
    input_hashes: dict[str, str],
    execution_mode: str = "real",
) -> str:
    t = REGISTRY[step.tool]
    payload = {
        "engine": ENGINE_VERSION,
        "execution_mode": execution_mode,
        "tool": t.id,
        "version": t.version,
        "params": step.params,
        "inputs": input_hashes,
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode()
    ).hexdigest()[:32]




def execute(spec: PipelineSpec, ctx: RunContext) -> dict:
    """Runs the steps in order. Returns the execution record. Raises EngineError or Cancelled."""
    problems = validate(spec)
    if problems:
        raise PlanInvalid(problems)
    hashes: dict[str, str] = {k: value_hash(ctx.workspace[k]) for k in spec.given if k in ctx.workspace}
    record: dict = {"engine": ENGINE_VERSION, "steps": [], "started": time.time(), "deterministic": True}
    n = len(spec.steps)
    for i, step in enumerate(spec.steps):
        ctx.check_cancelled()
        t = REGISTRY[step.tool]
        params = t.params.model_validate(step.params)
        inputs = {name: ctx.workspace[key] for name, key in step.inputs.items()}
        h = step_hash(
    step,
    {name: hashes[key] for name, key in step.inputs.items()},
    ctx.execution_mode,
)
        title = step_title(step)
        ctx.emit({"type": "step_started", "step": step.id, "tool": t.id, "title": title, "index": i, "total": n})
        t0 = time.time()
        cached = ctx.cache.get(h) if (ctx.cache and t.cacheable) else None
        try:
            if cached is not None:
                out = cached
            else:
                out = t.fn(ctx, params, **inputs) or {}
                if ctx.cache and t.cacheable:
                    ctx.cache.put(h, out)
        except (EngineError, Cancelled):
            raise
        except Exception as e:
            log.exception("step %s (%s) failed", step.id, t.id)
            raise EngineError("step_failed", f"{t.name} failed: {e}", recovery="Try again. If it fails again, open the Job log and report the trace id.", step=step.id) from e
        if isinstance(out, dict) and "_evidence" in out:
            ev = out.pop("_evidence")
            for k, v in ev.items():
                ctx.evidence.setdefault(k, []).extend(v)
        for name in t.outputs:
            key = step.outputs.get(name, name)
            if name not in out:
                raise EngineError("step_failed", f"{t.name} produced no '{name}'.", step=step.id)
            ctx.workspace[key] = out[name]
            hashes[key] = hashlib.sha256(f"{h}:{name}".encode()).hexdigest()[:24]
        if not t.deterministic:
            record["deterministic"] = False
        dt = time.time() - t0
        record["steps"].append({"id": step.id, "tool": t.id, "version": t.version, "hash": h, "cached": cached is not None, "seconds": round(dt, 2), "title": title})
        ctx.emit({"type": "step_finished", "step": step.id, "tool": t.id, "title": title, "index": i, "total": n, "seconds": round(dt, 2), "cached": cached is not None})
    record["finished"] = time.time()
    return record


class StoreCache:
    """Step outputs in object storage, keyed by step hash. Public data caches may be evicted at any
    time because they can be re-read (§11.3)."""

    def __init__(self, store):
        self.store = store

    def get(self, h: str):
        key = f"cache/steps/{h[:2]}/{h}.pkl"
        if not self.store.exists(key):
            return None
        try:
            return pickle.loads(self.store.get_bytes(key))
        except Exception:  # noqa: BLE001 - a broken cache entry is a miss
            return None

    def put(self, h: str, value) -> None:
        try:
            self.store.put_bytes(f"cache/steps/{h[:2]}/{h}.pkl", pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL))
        except Exception as e:  # noqa: BLE001
            log.warning("cache write failed: %s", e)
