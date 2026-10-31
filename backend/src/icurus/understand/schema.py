"""The research intent (spec p. 29, p. 66 §C.1), exported as a strict JSON schema.

G-1: `comparison` is an object `{type, against}` as in the p. 29 example. G-2: `question` and
`language` from the example are included as required strings."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

Frame = Literal["earth_geographic", "sky_icrs", "heliographic", "selenographic", "station", "global"]
Operation = Literal["retrieve", "measure", "detect", "segment", "classify", "forecast", "trend", "compare", "correlate", "characterise", "explain"]


class Target(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str
    frame: Frame
    role: Literal["subject", "comparison", "context"]


class TimeSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str
    start: str | None  # ISO 8601; null when not stated
    end: str | None
    relative: Literal["now", "recent", "historical", "future", "none"]


class Ask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: Operation
    measurand: str  # validated against the measurand list after extraction
    object: str | None
    sub_question: str | None  # Deep Research decomposition


class Comparison(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: str
    against: str


class ResearchIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str
    language: str
    kind: Literal["analytical", "explanatory", "mixed", "out_of_scope"]
    targets: list[Target]
    time: TimeSpec
    asks: list[Ask]
    comparison: Comparison | None
    audience: Literal["general", "student", "researcher"]
    output_hints: list[Literal["map", "timeseries", "image", "table", "chart", "none"]]
    assumptions: list[str]
    clarify: str | None
