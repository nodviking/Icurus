"""Where an answer runs (spec p. 36 §10.4): Base answers run in the API process with async I/O
when every task is local and its data is cached; anything else becomes an arq job; Deep Research
always runs as a job."""

from __future__ import annotations

from icurus.capabilities.registry import Registry
from icurus.execution.executor import TaskCache
from icurus.planning.compiler import TaskGraph


def runs_inline(graph: TaskGraph, registry: Registry, cached: set[str] | None = None) -> bool:
    if graph.mode != "base":
        return False
    for t in graph.tasks:
        cap = registry.by_id(t.capability)
        if cap is None or cap.host.worker != "backend" or cap.kind == "model":
            return False
        if cap.kind == "data" and (cached is None or t.id not in cached):
            return False
    return True


def cached_sources(graph: TaskGraph, cache: TaskCache, keys: dict[str, str]) -> set[str]:
    """Data tasks whose content key is in the cache."""
    return {tid for tid, k in keys.items() if cache.get(k) is not None}
