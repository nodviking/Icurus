"""Selection (spec p. 31 to 32 §8.6 to §8.10): hard filters, scoring, the model's choice among the
top chains, and the selection trace.

S(c) = wf F + wq Q + wa A - wt T - wk K - wu U, every term in [0, 1], weights by mode (Table 16).
In Base the top chain is taken without a model call unless the top two scores are within 0.05;
Mild and Deep always let the model choose among the top k per ask. The ChoiceSet enumerates only
the offered chain ids. Selection is reproducible from the intent, the registry and worker health.
"""

from __future__ import annotations

import itertools
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from icurus.capabilities.choice import choice_set_for
from icurus.capabilities.descriptor import CapabilityDescriptor
from icurus.capabilities.graph import Chain, best_first_backward, goals_for
from icurus.capabilities.registry import Registry
from icurus.conversation.modes import Mode
from icurus.engine.errors import EngineError
from icurus.llm.prompts import CHOOSE
from icurus.understand.schema import Ask, ResearchIntent
from icurus.understand.timeparse import Interval

TIE = 0.05
DISALLOWED_LICENCE_WORDS = ("non-commercial only", "no redistribution")
UNKNOWN_SKILL = 0.6


@dataclass
class Context:
    """What the chain must serve: the resolved targets (frame, area) and the interval."""

    frame: str
    interval: Interval | None
    area_km2: float | None = None
    health: dict[str, str] = field(default_factory=dict)  # worker id -> state
    ask_object: str | None = None
    now: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class Selection:
    intent: ResearchIntent
    mode: str
    shortlist: dict[int, list[Chain]]
    rejected: list[Chain]
    choice: dict[int, Chain]
    context_chains: list[Chain]
    reasons: dict[str, str]
    declined: str | None = None
    llm_used: bool = False

    def trace(self) -> dict[str, Any]:
        """The selection_traces row (p. 32 §8.10)."""

        def row(c: Chain) -> dict[str, Any]:
            return {"id": c.id, "ask_index": c.ask_index, "chain": c.root.signature(), "capabilities": c.root.ids(), "scores": c.scores, "total": c.total}

        return {
            "candidates": [row(c) for chains in self.shortlist.values() for c in chains],
            "choice": {"mode": self.mode, "by_model": self.llm_used, "chosen": {str(i): {**row(c), "reason": self.reasons.get(c.id, "")} for i, c in self.choice.items()}, "extra_context": [{**row(c), "reason": self.reasons.get(c.id, "")} for c in self.context_chains], "declined": self.declined},
            "rejected": [{"chain": c.root.signature(), "ask_index": c.ask_index, "filter": c.rejected_by, "reason": c.reason} for c in self.rejected],
        }


# ---------- hard filters (p. 31) ----------


def _covers(temporal: str | None, iv: Interval | None) -> bool:
    if not temporal or iv is None:
        return True
    start, _, end = temporal.partition("/")
    s = datetime.fromisoformat(start + "T00:00:00+00:00")
    if iv.start < s:
        return False
    return end in ("now", "") or iv.end <= datetime.fromisoformat(end + "T00:00:00+00:00") + timedelta(days=1)


def hard_filter(c: Chain, ctx: Context, mode: Mode) -> tuple[str, str] | None:
    for cap in c.caps:
        if cap.frames and ctx.frame not in cap.frames and (cap.operation == "retrieve" or cap.kind == "model"):
            return "frame", f"{cap.id} does not serve {ctx.frame} targets"
    if ctx.ask_object:
        named = [x for x in c.caps if x.objects]
        if named and not any(ctx.ask_object in x.objects for x in named):
            return "object", f"no step of {c.root.signature()} is about {ctx.ask_object.replace('_', ' ')}"
    for cap in c.caps:
        days = cap.validity.constraints.get("recent_days")
        if days and ctx.interval and ctx.interval.start < ctx.now - timedelta(days=days):
            return "coverage_dates", f"{cap.id} covers the last {days} days only"
        if not _covers(cap.validity.temporal, ctx.interval):
            return "coverage_dates", f"{cap.id} covers {cap.validity.temporal} only"
        if cap.validity.max_area_km2 and ctx.area_km2 and ctx.area_km2 > cap.validity.max_area_km2:
            return "max_area", f"{cap.id} allows at most {cap.validity.max_area_km2:g} km²"
    for cap in c.caps:
        if cap.status == "experimental" and not mode.experimental_allowed:
            return "status", f"{cap.id} is experimental (Deep Research only)"
        if cap.status not in ("implemented", "experimental"):
            return "status", f"{cap.id} is {cap.status}"
        if any(w in cap.licence.lower() for w in DISALLOWED_LICENCE_WORDS):
            return "licence", f"{cap.id}: {cap.licence}"
    return None


# ---------- scoring (p. 31 §8.6) ----------


def fit(c: Chain, ask: Ask, ctx: Context) -> float:
    goal = c.root.cap
    carriers = [x for x in c.caps if ask.measurand in x.measurands] or [goal]
    source_objects = {o for x in c.root.sources() for o in x.objects}
    objects = {o for x in c.caps for o in x.objects}
    slots = [
        1.0 if goal.operation == ask.operation else 0.5,  # G-25: operation as a scored slot
        1.0 if ask.measurand in goal.measurands else 0.75 if carriers[0] is not goal else 0.0,
        1.0 if not ask.object or ask.object in source_objects else 0.75 if ask.object in objects else 0.5,
        1.0 if all(not s.frames or ctx.frame in s.frames or "global" in s.frames for s in c.root.sources()) else 0.5,
        1.0,  # resolution: no resolution is asked for yet
        1.0 if all(_covers(x.validity.temporal, ctx.interval) for x in c.caps) else 0.0,
    ]
    return sum(slots) / len(slots)


def quality(c: Chain) -> float:
    models = [x for x in c.caps if x.kind == "model"]
    if not models:
        return 1.0
    return min((x.skill.value if x.skill.value is not None and 0 <= x.skill.value <= 1 else UNKNOWN_SKILL) for x in models)


def availability(c: Chain, health: dict[str, str]) -> float:
    a = 1.0
    for x in c.caps:
        w = x.host.worker
        if w == "backend":
            continue
        if health.get(w) in ("online", "busy"):
            continue
        a = min(a, 0.5 if x.host.fallback else 0.0)
    return a


def cost(c: Chain, mode: Mode) -> float:
    gpu = sum(x.cost.gpu_seconds for x in c.caps) / mode.gpu_budget_s
    data = sum(x.cost.data_mb for x in c.caps) / mode.data_budget_mb
    tokens = sum(x.cost.llm_tokens for x in c.caps) / mode.llm_tokens
    return min(1.0, (gpu + data + tokens) / 3)


def uncertainty(c: Chain) -> float:
    predicted = any(x.provenance_tag == "model_prediction" for x in c.caps)
    observed = any(x.provenance_tag in ("measured", "catalogue") for x in c.caps if x.kind == "data")
    return 1.0 if predicted and not observed else 0.0


def score(c: Chain, ask: Ask, ctx: Context, mode: Mode) -> Chain:
    w = mode.weights
    t = {"F": fit(c, ask, ctx), "Q": quality(c), "A": availability(c, ctx.health), "T": min(1.0, c.root.p95() / mode.wall_hard_s), "K": cost(c, mode), "U": uncertainty(c)}
    c.scores = {k: round(v, 4) for k, v in t.items()}
    c.total = round(w["wf"] * t["F"] + w["wq"] * t["Q"] + w["wa"] * t["A"] - w["wt"] * t["T"] - w["wk"] * t["K"] - w["wu"] * t["U"], 4)
    return c


# ---------- choice (p. 31 §8.7) ----------


def shortlist_table(intent: ResearchIntent, shortlist: dict[int, list[Chain]]) -> str:
    lines = [f"Question: {intent.question}", f"Kind: {intent.kind}; audience: {intent.audience}"]
    for i, chains in shortlist.items():
        a = intent.asks[i]
        lines.append(f"Ask {i}: {a.operation} {a.measurand}" + (f" of {a.object}" if a.object else ""))
        for c in chains:
            caps = c.caps
            notes = "; ".join(x.validity.notes for x in caps if x.validity.notes)
            lines.append(f"  {c.id}: {' then '.join(x.title for x in reversed(caps))} | fit {c.scores['F']:.2f} | quality {c.scores['Q']:.2f} | availability {c.scores['A']:.2f} | about {c.root.p95():.0f} s" + (f" | {notes}" if notes else ""))
    return "\n".join(lines)


def needs_choice(shortlist: dict[int, list[Chain]], mode: Mode) -> bool:
    if mode.name != "base":
        return any(shortlist.values())
    return any(len(cs) > 1 and cs[0].total - cs[1].total < TIE for cs in shortlist.values())


async def select(intent: ResearchIntent, mode: Mode, registry: Registry, contexts: list[Context], gateway=None, answer_id: str | None = None) -> Selection:
    """`contexts[i]` serves `intent.asks[i]` (the first subject target and the interval)."""
    shortlist: dict[int, list[Chain]] = {}
    rejected: list[Chain] = []
    if intent.kind not in ("analytical", "mixed"):
        return Selection(intent, mode.name, {}, [], {}, [], {}, declined=None)
    for i, ask in enumerate(intent.asks):
        if ask.operation == "explain":
            continue
        contexts[i].ask_object = ask.object
        goals = goals_for(registry, ask.operation, ask.measurand, ask.object)
        feasible = []
        for c in best_first_backward(registry, goals, i, ask.measurand, ask.object):
            if why := hard_filter(c, contexts[i], mode):
                c.rejected_by, c.reason = why
                rejected.append(c)
            else:
                feasible.append(score(c, ask, contexts[i], mode))
        feasible.sort(key=lambda c: (-c.total, c.root.signature()))
        shortlist[i] = feasible[: mode.k]
    n = itertools.count(1)
    for chains in shortlist.values():
        for c in chains:
            c.id = f"c{next(n)}"
    choice = {i: cs[0] for i, cs in shortlist.items() if cs}
    reasons = {c.id: "highest score" for c in choice.values()}
    sel = Selection(intent, mode.name, shortlist, rejected, choice, [], reasons)
    offered = [c.id for cs in shortlist.values() for c in cs]
    if offered and needs_choice(shortlist, mode) and gateway is not None:
        schema = choice_set_for(offered)
        try:
            reply = await gateway.structured("choose", CHOOSE, shortlist_table(intent, shortlist), schema, mode=mode.name, answer_id=answer_id)
        except EngineError as e:
            # resilience (N-04): the top-scored chains stand when the model cannot choose
            for c in sel.choice.values():
                sel.reasons[c.id] = f"highest score; the model could not choose ({e.code})"
            widen(sel, mode)
            return sel
        by_id = {c.id: c for cs in shortlist.values() for c in cs}
        for ch in reply.choices:
            c = by_id[ch.chain_id]
            if c.ask_index == ch.ask_index:
                sel.choice[ch.ask_index] = c
                sel.reasons[c.id] = ch.reason
        limit = min(2 if mode.name == "mild" else 5 if mode.name == "deep" else 0, max(0, mode.chains[1] - len(sel.choice)))
        for ch in reply.extra_context[:limit]:
            c = by_id[ch.chain_id]
            if c not in sel.choice.values():
                sel.context_chains.append(c)
                sel.reasons[c.id] = ch.reason
        sel.declined = reply.decline
        sel.llm_used = True
    widen(sel, mode)
    return sel


def widen(sel: Selection, mode: Mode) -> None:
    """Holds a mode to the least number of chains it promises (Table 17): the model may offer context
    chains but need not, and without this Mild and Deep ran one chain, like Base. The next best
    feasible chains are added, a different data source first so cross-checking can compare them.
    What runs is recorded in the trace and in the answer's budget."""
    lo = mode.chains[0]
    picked = [*sel.choice.values(), *sel.context_chains]
    if len(picked) >= lo or not picked:
        return
    seen = {c.root.signature() for c in picked}
    sources = {s.id for c in picked for s in c.root.sources()}
    models = sum(1 for c in picked for x in c.caps if x.kind == "model")
    pool = [c for cs in sel.shortlist.values() for c in cs if c.root.signature() not in seen and c.scores.get("A", 0) > 0 and c.root.p95() <= mode.wall_hard_s]
    pool.sort(key=lambda c: (all(s.id in sources for s in c.root.sources()), -c.total, c.root.signature()))
    for c in pool:
        if len(picked) >= lo:
            break
        extra = sum(1 for x in c.caps if x.kind == "model")
        if models + extra > mode.model_calls or c.root.signature() in seen:
            continue
        new_source = any(s.id not in sources for s in c.root.sources())
        sel.context_chains.append(c)
        sel.reasons[c.id] = "a second data source, to cross-check the result" if new_source else "another method on the same data, to cross-check the result"
        picked.append(c)
        seen.add(c.root.signature())
        models += extra
        sources |= {s.id for s in c.root.sources()}


async def store_trace(db, answer_id: str, sel: Selection) -> str:
    from icurus.db.models import SelectionTrace

    t = sel.trace()
    row = SelectionTrace(answer_id=answer_id, candidates=json.loads(json.dumps(t["candidates"])), choice=t["choice"], rejected=t["rejected"])
    db.add(row)
    await db.flush()
    return row.id


def describe(cap: CapabilityDescriptor) -> str:
    return f"{cap.title} ({cap.id})"
