"""The finding (spec p. 48 §15.1) and the fact sheet (§15.5). A finding is immutable once
written; a re-run produces new findings with new ids.

G-24: Table 37 gives the `findings` table columns kind, value, display, provenance, validity and
importance; the finding's title, ask index, context, data reference and visual hints are kept in
`display.meta`.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from icurus.core.ids import short_id

FindingKind = Literal["quantity", "series", "field", "event_list", "object", "category", "comparison", "text"]
TAG_LABELS = {"measured": "Measured", "derived": "Derived", "model_prediction": "Model prediction", "reanalysis": "Reanalysis", "forecast": "Forecast", "catalogue": "Catalogue", "explanation": "Explanation", "unavailable": "Unavailable"}


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Uncertainty(_M):
    low: float | None = None
    high: float | None = None
    type: str = "interval_95"


class Value(_M):
    magnitude: float | int | str | None
    unit: str
    uncertainty: Uncertainty | None = None


class Display(_M):
    value: str
    range: str | None = None
    sentence: str
    words: str | None = None  # calibrated wording from the lexicons (Table 30)


class Provenance(_M):
    tag: str
    capability: str
    task: str | None = None
    sources: list[str] = Field(default_factory=list)
    model: str | None = None


class Check(_M):
    id: str
    result: Literal["pass", "warn", "fail", "not_applicable", "could_not_run"]
    note: str = ""


class Validity(_M):
    status: Literal["pass", "warn", "fail", "unchecked"] = "unchecked"
    checks: list[Check] = Field(default_factory=list)


class Context(_M):
    type: str
    finding: str
    relation: str


class DataRef(_M):
    artifact: str | None = None
    table: str | None = None


class Finding(_M):
    id: str = Field(default_factory=lambda: short_id("f_", 8))
    ask_index: int | None = None
    kind: FindingKind
    title: str
    value: Value
    display: Display
    provenance: Provenance
    context: list[Context] = Field(default_factory=list)
    validity: Validity = Field(default_factory=Validity)
    importance: float = 0.0
    data_ref: DataRef = Field(default_factory=DataRef)
    visual_hints: list[str] = Field(default_factory=list)

    def to_row(self, answer_id: str, task_id: str | None = None) -> dict[str, Any]:
        d = self.model_dump(mode="json")
        meta = {k: d[k] for k in ("title", "ask_index", "context", "data_ref", "visual_hints")}
        return {"id": self.id, "answer_id": answer_id, "task_id": task_id, "kind": self.kind, "value": d["value"], "display": {**d["display"], "meta": meta}, "provenance": d["provenance"], "validity": d["validity"], "importance": self.importance}

    @classmethod
    def from_row(cls, row: Any) -> Finding:
        display = dict(row.display)
        meta = display.pop("meta", {})
        return cls(id=row.id, kind=row.kind, value=row.value, display=display, provenance=row.provenance, validity=row.validity, importance=row.importance, **meta)


class FactSheet(_M):
    """What the narrator receives: ordered findings with display strings, provenance and validity,
    plus the assumptions and the gaps (p. 49 §15.5)."""

    findings: list[Finding]
    assumptions: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)

    def for_prompt(self, ids: list[str] | None = None) -> str:
        lines = []
        for f in self.findings:
            if ids is not None and f.id not in ids:
                continue
            if f.validity.status == "fail":
                continue  # withheld (Table 30)
            caveat = " (with a caveat)" if f.validity.status == "warn" else ""
            words = f"; {f.display.words}" if f.display.words else ""
            spread = f"; range {f.display.range}" if f.display.range else ""
            notes = "".join(f"; caveat: {c.note}" for c in f.validity.checks if c.result == "warn" and c.note)
            lines.append(f"{{{f.id}}} {f.title}: {f.display.sentence} [{TAG_LABELS[f.provenance.tag]}]{caveat}{words}{spread}{notes}")
        if self.assumptions:
            lines.append("Assumptions: " + "; ".join(self.assumptions))
        if self.gaps:
            lines.append("Limitations: " + "; ".join(self.gaps))
        return "\n".join(lines)
