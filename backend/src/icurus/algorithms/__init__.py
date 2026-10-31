"""The scientific algorithm library (ICU-BE-003 §13): deterministic, explainable functions, each
registered as a capability. `ALGORITHMS` maps a capability id to an adapter that takes the input
data payloads and parameters and returns a raw output: named quantities with units and
intervals, plus series or events where the algorithm produces them."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

Adapter = Callable[[list[dict[str, Any]], dict[str, Any]], dict[str, Any]]
ALGORITHMS: dict[str, Adapter] = {}


def register(cid: str) -> Callable[[Adapter], Adapter]:
    def deco(f: Adapter) -> Adapter:
        ALGORITHMS[cid] = f
        return f

    return deco


def q(value: float | str | None, unit: str, low: float | None = None, high: float | None = None, interval: str | None = None, **extra: Any) -> dict[str, Any]:
    """One quantity in a raw output."""
    out: dict[str, Any] = {"value": value, "unit": unit}
    if low is not None or high is not None:
        out["uncertainty"] = {"low": low, "high": high, "type": interval or "interval_95"}
    out.update(extra)
    return out


def load_all() -> None:
    from icurus.algorithms import anomaly, atmos, events, extra, extremes, ocean, seismic, solar, space, trend  # noqa: F401
