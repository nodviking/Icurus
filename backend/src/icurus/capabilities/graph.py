"""The capability graph and the backward search (spec p. 30 §8.5, p. 32 §8.9).

The registry is a bipartite graph of data kinds and capabilities. For an ask, the search runs
backwards from the capabilities that produce the requested measurand by the requested operation to
source capabilities, up to depth five. A consumed `target` is met by the resolved target itself.
Port constraints (sensor, bands) prune a link as soon as they fail. Chains come out in order of
accumulated cost (best first); constraint filters on the whole chain run afterwards so the trace can
say which filter removed a chain.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field

from icurus.capabilities.descriptor import CapabilityDescriptor, Port
from icurus.capabilities.registry import Registry

MAX_DEPTH = 5
MAX_ALTERNATIVES = 40


@dataclass(frozen=True)
class Node:
    """One capability in a chain with the sub-chains that feed its ports."""

    cap: CapabilityDescriptor
    inputs: tuple[Node, ...] = ()

    def caps(self) -> list[CapabilityDescriptor]:
        out = [self.cap]
        for n in self.inputs:
            out += n.caps()
        return out

    def ids(self) -> list[str]:
        return [c.id for c in self.caps()]

    def sources(self) -> list[CapabilityDescriptor]:
        return [self.cap] if not self.inputs and self.cap.operation == "retrieve" else [c for n in self.inputs for c in n.sources()]

    def depth(self) -> int:
        return 1 + max((n.depth() for n in self.inputs), default=0)

    def p95(self) -> float:
        """Critical path latency: inputs run in parallel."""
        return self.cap.latency_s.p95 + max((n.p95() for n in self.inputs), default=0.0)

    def p50(self) -> float:
        return self.cap.latency_s.p50 + max((n.p50() for n in self.inputs), default=0.0)

    def signature(self) -> str:
        if not self.inputs:
            return self.cap.id
        return f"{self.cap.id}(" + ", ".join(n.signature() for n in self.inputs) + ")"


@dataclass
class Chain:
    ask_index: int
    root: Node
    id: str = ""
    scores: dict[str, float] = field(default_factory=dict)
    total: float = 0.0
    rejected_by: str | None = None
    reason: str = ""

    @property
    def caps(self) -> list[CapabilityDescriptor]:
        return self.root.caps()


def compatible(consumer: Port, producer: Port, producer_cap: CapabilityDescriptor) -> bool:
    """Port constraints: sensors must meet, the consumer's bands must be among the producer's, and
    a consumer that names measurands or objects only takes data that carries one of them."""
    c, p = consumer.constraints, producer.constraints
    if "sensor" in c and "sensor" in p and not set(c["sensor"]) & set(p["sensor"]):
        return False
    if "bands" in c and "bands" in p and not set(c["bands"]) <= set(p["bands"]):
        return False
    if "measurands" in c and producer_cap.measurands and not set(c["measurands"]) & set(producer_cap.measurands):
        return False
    return not ("objects" in c and producer_cap.objects and not set(c["objects"]) & set(producer_cap.objects))


def transparent(cap: CapabilityDescriptor, measurand: str | None) -> bool:
    """A capability that does not itself name the measurand passes through its input's (a trend
    test on temperature is a trend of temperature)."""
    return bool(measurand) and measurand not in cap.measurands


def _feeds(registry: Registry, port: Port) -> list[CapabilityDescriptor]:
    out = []
    for d in registry:
        if any(set(pp.kinds()) & set(port.kinds()) and compatible(port, pp, d) for pp in d.produces):
            out.append(d)
    return out


def expand(registry: Registry, cap: CapabilityDescriptor, depth: int, want: tuple[str | None, str | None] = (None, None), seen: frozenset[str] = frozenset()) -> list[Node]:
    """Every way to feed `cap` within the depth limit. `want` is the (measurand, object) the
    chain must carry up to a transparent capability."""
    if depth > MAX_DEPTH or cap.id in seen:
        return []
    measurand, obj = want
    passes = transparent(cap, measurand)
    ports = [p for p in cap.consumes if not p.optional and p.kind != "target"]
    if not ports:
        # a source: when it must supply the measurand, it has to name it (and the object, if it names objects)
        if passes:
            return []
        if obj and cap.objects and obj not in cap.objects and measurand and measurand in cap.measurands and cap.operation == "retrieve":
            return []
        return [Node(cap)]
    options: list[list[Node]] = []
    for i, port in enumerate(ports):
        alts: list[Node] = []
        sub_want = want if passes and i == 0 else (None, None)
        for producer in _feeds(registry, port):
            if sub_want[0] and not transparent(producer, sub_want[0]) and sub_want[1] and producer.objects and sub_want[1] not in producer.objects:
                continue
            alts += expand(registry, producer, depth + 1, sub_want, seen | {cap.id})
        if not alts:
            return []
        alts.sort(key=lambda n: (n.p50(), n.signature()))
        options.append(alts[:MAX_ALTERNATIVES])
    return [Node(cap, tuple(combo)) for combo in itertools.islice(itertools.product(*options), MAX_ALTERNATIVES)]


def goals_for(registry: Registry, operation: str, measurand: str, obj: str | None) -> list[CapabilityDescriptor]:
    """Capabilities that answer an ask: they name the measurand, or (frame-neutral algorithms) do
    the asked operation on whatever measurand flows in. Operation is scored, not required (G-25)."""
    out = []
    for d in registry:
        if d.operation == "explain":
            continue
        names = measurand in d.measurands
        generic = not d.measurands and d.kind == "algorithm" and d.operation == operation and d.consumes
        if not (names or generic):
            continue
        if names and obj and d.objects and obj not in d.objects:
            continue
        out.append(d)
    if not out and obj:
        # Fallback: if no capabilities matched with the specific obj filter,
        # retry without the obj filter so we do not drop capabilities when obj is non-standard
        return goals_for(registry, operation, measurand, None)
    return out



def best_first_backward(registry: Registry, goals: list[CapabilityDescriptor], ask_index: int, measurand: str | None = None, obj: str | None = None) -> list[Chain]:
    nodes: list[Node] = []
    for g in goals:
        nodes += expand(registry, g, 1, (measurand, obj))
    unique = {n.signature(): n for n in nodes}
    ordered = sorted(unique.values(), key=lambda n: (n.p50(), sum(c.cost.data_mb + c.cost.gpu_seconds for c in n.caps()), n.signature()))
    return [Chain(ask_index, n) for n in ordered]
