"""Capability definitions: the descriptor the backend registry reads (ICU-BE-003 Section 8.2) plus the
functions that load, run, mock and self-test the capability on a worker."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .errors import WorkerError


class Cancelled(Exception):
    """Raised inside a running task when the caller cancelled it or its deadline passed."""


@dataclass
class LocalArtifact:
    name: str
    path: Path
    content_type: str = "application/octet-stream"


@dataclass
class RawResult:
    """What an adapter returns. ``raw`` holds structured raw outputs (picks, detections, vote fractions)
    returned in full, as Section 11.2 requires; bulky arrays go to ``artifacts``."""

    metrics: list[dict[str, Any]] = field(default_factory=list)
    artifacts: list[LocalArtifact] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)
    input_stats: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    model: dict[str, Any] = field(default_factory=dict)

    def metric(self, name: str, value: Any, unit: str) -> "RawResult":
        if value is not None:
            value = float(value) if not isinstance(value, (int, bool)) else value
        self.metrics.append({"name": name, "value": value, "unit": unit})
        return self


@dataclass
class RunContext:
    task_id: str
    capability: str
    inputs: list[Any]
    params: dict[str, Any]
    model: Any
    device: str
    workdir: Path
    settings: Any
    cancel_event: threading.Event
    deadline: float
    _progress: Callable[[float, str | None], None]
    timing: dict[str, float] = field(default_factory=dict)
    outputs: list[Any] = field(default_factory=list)  # OutputSpec list: which artifacts the backend wants uploaded

    def progress(self, fraction: float, message: str | None = None) -> None:
        self.check()
        self._progress(max(0.0, min(1.0, float(fraction))), message)

    def check(self) -> None:
        """Adapters call this between steps; it raises when the task must stop."""
        if self.cancel_event.is_set():
            raise Cancelled()
        if time.time() > self.deadline:
            self.cancel_event.set()
            raise WorkerError("deadline_exceeded", "The task did not finish before its deadline.")

    def timed(self, key: str):
        ctx = self

        class _T:
            def __enter__(self):
                self.t = time.perf_counter()

            def __exit__(self, *exc):
                ctx.timing[key] = ctx.timing.get(key, 0.0) + time.perf_counter() - self.t

        return _T()

    def param(self, name: str, default: Any = None) -> Any:
        return self.params.get(name, default)

    def input(self, index: int = 0, kind: str | None = None):
        if kind is not None:
            for i in self.inputs:
                if i.kind == kind:
                    return i
            raise WorkerError("invalid_input", f"An input of kind {kind!r} is required.")
        if len(self.inputs) <= index:
            raise WorkerError("invalid_input", f"Capability {self.capability} needs at least {index + 1} input(s).")
        return self.inputs[index]


Availability = tuple[str, str | None]  # (status, reason); status in implemented|experimental|planned|unavailable


@dataclass
class Capability:
    id: str
    version: str
    descriptor: dict[str, Any]
    model_key: str | None
    load: Callable[[str, Any], Any] | None
    infer: Callable[[RunContext], RawResult] | None
    mock: Callable[[RunContext], RawResult]
    gpu: int = 0
    allow_cpu: bool = False
    status: str = "implemented"
    check: Callable[[], Availability] | None = None
    selftest: Callable[[], dict[str, Any]] | None = None  # returns a TaskRequest-like dict and a judge
    model_card: dict[str, Any] = field(default_factory=dict)

    def availability(self, mock: bool) -> Availability:
        if self.status == "planned" or self.infer is None:
            return ("planned", self.descriptor.get("validity", {}).get("notes"))
        if mock:
            return ("mock", "MODEL_MODE=mock: results are synthetic and must not be shown as model outputs")
        if self.check is not None:
            try:
                state, reason = self.check()
            except Exception as exc:  # a failing check must not break /v1/capabilities
                return ("unavailable", f"availability check failed: {type(exc).__name__}: {exc}")
            if state != "ok":
                return ("unavailable", reason)
        return (self.status, None)

    def public(self, mock: bool, worker: str) -> dict[str, Any]:
        status, reason = self.availability(mock)
        d = dict(self.descriptor)
        d.update(
            {
                "id": self.id,
                "version": self.version,
                "kind": "model",
                "host": {"worker": worker, "gpu": self.gpu, "cpu_fallback": self.allow_cpu},
                "status": status if status != "mock" else self.status,
                "runnable": status in {"implemented", "experimental", "mock"},
                "mode": "mock" if mock else "real",
                "unavailable_reason": reason if status not in {"implemented", "experimental"} else None,
                "model_key": self.model_key,
                "model_card": self.model_card,
            }
        )
        return d
