"""The answer document (spec p. 52 §17.1): typed blocks that keep text, numbers and visuals apart.
Text blocks reference findings by placeholder ({f_xx}); the renderer substitutes the display
string, so a number in a sentence is always the post-processed one."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class _B(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Paragraph(_B):
    type: Literal["paragraph"] = "paragraph"
    text: str
    refs: list[str] = Field(default_factory=list)


class KpiItem(_B):
    finding: str


class KpiRow(_B):
    type: Literal["kpi_row"] = "kpi_row"
    items: list[KpiItem]


class VisualBlock(_B):
    type: Literal["visual"] = "visual"
    visual: str


class Heading(_B):
    type: Literal["heading"] = "heading"
    text: str


class MethodNote(_B):
    type: Literal["method_note"] = "method_note"
    text: str


class Limitations(_B):
    type: Literal["limitations"] = "limitations"
    items: list[str]


class Source(_B):
    name: str
    id: str
    licence: str = ""


class Sources(_B):
    type: Literal["sources"] = "sources"
    items: list[Source]


class FollowUps(_B):
    type: Literal["follow_ups"] = "follow_ups"
    items: list[str]


Block = Annotated[Paragraph | KpiRow | VisualBlock | Heading | MethodNote | Limitations | Sources | FollowUps, Field(discriminator="type")]


class Trust(_B):
    grade: Literal["A", "B", "C", "D"]
    reasons: list[str]


class AnswerDocument(BaseModel):
    model_config = ConfigDict(extra="allow")  # budget, upgrade and label travel with the document
    answer_id: str
    mode: Literal["base", "mild", "deep"]
    status: str
    headline: str
    blocks: list[Block]
    trust: Trust | None = None
    trace_ref: str | None = None
    label: str | None = None  # "Explanation" or "Refusal"

    def as_json(self) -> dict[str, Any]:
        return self.model_dump(mode="json", exclude_none=False)
