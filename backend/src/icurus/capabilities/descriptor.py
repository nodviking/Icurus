"""The capability descriptor (spec p. 29 §8.2): every model, algorithm and data connector is
registered with the same description of what it consumes and produces, where it is valid, what
it costs and where it runs."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from icurus.capabilities.vocab import (
    DATA_KINDS,
    FRAMES,
    HOSTS,
    MEASURANDS,
    OPERATIONS,
    PROVENANCE_TAGS,
    VALIDITY_CHECKS,
)

Status = Literal["implemented", "experimental", "planned", "unavailable", "failed"]


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Port(_M):
    """One input or output. `any_of` lists alternative kinds ("a series", "a raster")."""

    kind: str
    any_of: list[str] = Field(default_factory=list)
    constraints: dict[str, Any] = Field(default_factory=dict)
    classes: list[str] = Field(default_factory=list)
    optional: bool = False

    @field_validator("kind")
    @classmethod
    def _known(cls, v: str) -> str:
        if v not in DATA_KINDS:
            raise ValueError(f"unknown data kind {v!r}")
        return v

    @field_validator("any_of")
    @classmethod
    def _known_all(cls, v: list[str]) -> list[str]:
        for k in v:
            if k not in DATA_KINDS:
                raise ValueError(f"unknown data kind {k!r}")
        return v

    def kinds(self) -> list[str]:
        return [self.kind, *self.any_of]


class Validity(_M):
    temporal: str | None = None  # "start/end" in ISO 8601, "now" allowed as end
    max_area_km2: float | None = None
    notes: str = ""
    constraints: dict[str, Any] = Field(default_factory=dict)


class Skill(_M):
    metric: str | None = None
    value: float | None = None
    source: str | None = None


class Cost(_M):
    gpu_seconds: float = 0
    llm_tokens: int = 0
    data_mb: float = 0


class Latency(_M):
    p50: float
    p95: float


class Host(_M):
    worker: str = "backend"
    fallback: str | None = None

    @model_validator(mode="after")
    def _known(self) -> Host:
        for h in (self.worker, self.fallback):
            if h is not None and h not in HOSTS:
                raise ValueError(f"unknown host {h!r}")
        return self


class CapabilityDescriptor(_M):
    id: str
    version: str = "1.0.0"
    title: str
    summary: str
    kind: Literal["model", "algorithm", "data", "composite"]
    operation: str
    consumes: list[Port] = Field(default_factory=list)
    produces: list[Port]
    measurands: list[str] = Field(default_factory=list)
    objects: list[str] = Field(default_factory=list)
    frames: list[str] = Field(default_factory=list)  # empty: any frame (frame-neutral algorithms)
    validity: Validity = Field(default_factory=Validity)
    skill: Skill = Field(default_factory=Skill)
    cost: Cost = Field(default_factory=Cost)
    latency_s: Latency
    host: Host = Field(default_factory=Host)
    provenance_tag: str
    status: Status
    licence: str
    checks: list[str] = Field(default_factory=list)  # which V-checks apply (p. 56)
    params_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _vocabulary(self) -> CapabilityDescriptor:
        if self.operation not in OPERATIONS:
            raise ValueError(f"{self.id}: unknown operation {self.operation!r}")
        for m in self.measurands:
            if m not in MEASURANDS:
                raise ValueError(f"{self.id}: unknown measurand {m!r}")
        for f in self.frames:
            if f not in FRAMES:
                raise ValueError(f"{self.id}: unknown frame {f!r}")
        if self.provenance_tag not in PROVENANCE_TAGS:
            raise ValueError(f"{self.id}: unknown provenance tag {self.provenance_tag!r}")
        for c in self.checks:
            if c not in VALIDITY_CHECKS:
                raise ValueError(f"{self.id}: unknown check {c!r}")
        prefix = {"model": "model.", "algorithm": "algo.", "data": "data.", "composite": "algo."}[self.kind]
        if not self.id.startswith(prefix):
            raise ValueError(f"{self.id}: a {self.kind} id starts with {prefix!r}")
        return self

    def produced_kinds(self) -> set[str]:
        return {k for p in self.produces for k in p.kinds()}

    def consumed_kinds(self) -> set[str]:
        return {k for p in self.consumes for k in p.kinds()}

    def available(self) -> bool:
        return self.status in ("implemented", "experimental")
