"""Research modes (spec p. 33 to 34 §9, Table 17; weights Table 16, p. 31). A mode is the same
pipeline with different budgets, search breadth, verification depth and answer form."""

from __future__ import annotations

from dataclasses import dataclass

from icurus.core.config import settings


@dataclass(frozen=True)
class Mode:
    name: str
    llm_calls: tuple[int, int]
    llm_tokens: int  # hard ceiling (Q-1)
    chains: tuple[int, int]
    gather_rounds: int
    model_calls: int
    wall_p75_s: float
    wall_hard_s: float
    plan_review: str  # inline | optional | required
    visuals: tuple[int, int]
    words: tuple[int, int]
    k: int  # candidate chains shown to the model per ask (p. 31 §8.7)
    weights: dict[str, float]
    gpu_budget_s: float
    data_budget_mb: float
    experimental_allowed: bool


def _w(name: str, default: dict[str, float]) -> dict[str, float]:
    return {**default, **(settings().selection_weights.get(name) or {})}


def mode(name: str) -> Mode:
    tokens = settings().mode_tokens_max
    if name == "base":
        return Mode("base", (2, 3), tokens["base"], (1, 1), 1, 1, 20, 45, "inline", (1, 2), (80, 200), 3, _w("base", {"wf": 0.35, "wq": 0.15, "wa": 0.20, "wt": 0.20, "wk": 0.05, "wu": 0.05}), 300, 500, False)
    if name == "mild":
        return Mode("mild", (3, 5), tokens["mild"], (2, 4), 1, 2, 60, 120, "optional", (2, 4), (250, 600), 3, _w("mild", {"wf": 0.35, "wq": 0.20, "wa": 0.15, "wt": 0.10, "wk": 0.10, "wu": 0.10}), 600, 2000, False)
    if name == "deep":
        return Mode("deep", (8, 14), tokens["deep"], (4, 10), 2, 6, 480, 900, "required", (6, 12), (1500, 4000), 5, _w("deep", {"wf": 0.30, "wq": 0.30, "wa": 0.10, "wt": 0.05, "wk": 0.05, "wu": 0.20}), 3600, 10000, True)
    raise ValueError(f"unknown mode {name!r}")
