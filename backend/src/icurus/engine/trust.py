"""The trust layer's arithmetic (ICU-VIS-001 §8): check outcomes, the partition (R-6) and the
provisional Trust grade (OQ-4)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal

Status = Literal["pass", "warn", "fail", "not_applicable", "could_not_run"]

CHECK_NAMES = {
    "CC-1": "Cloud and cloud shadow",
    "CC-2": "Terrain illumination and cast shadow",
    "CC-3": "Season mismatch",
    "CC-4": "Sensor and processing mismatch",
    "CC-5": "Coverage and sample size",
    "CC-6": "Snow and ice",
    "CC-7": "Model domain",
    "CC-8": "Area integrity",
}


@dataclass
class CheckOutcome:
    id: str
    status: Status
    reason: str
    #: share of the Region (or of the changed pixels, for change Results) the confounder affects
    affected_share: float | None = None
    #: area of the measured change this check explains, km² (part of the confounded remainder)
    explained_km2: float = 0.0
    mask_key: str | None = None
    detail: dict = field(default_factory=dict)

    @property
    def name(self) -> str:
        return CHECK_NAMES[self.id]

    def to_dict(self) -> dict:
        return {**asdict(self), "name": self.name}


def band(value: float, warn: float, fail: float) -> Status:
    """pass below `warn`, warn from `warn` to `fail` (inclusive), fail above `fail`."""
    if value < warn:
        return "pass"
    if value <= fail:
        return "warn"
    return "fail"


def trust_grade(checks: list[CheckOutcome], coverage: float, confounded_share: float) -> str:
    """The provisional rule of ICU-VIS-001 §8.11, verbatim."""
    applicable = [c for c in checks if c.status != "not_applicable"]
    fails = [c for c in applicable if c.status in ("fail", "could_not_run")]
    warns = [c for c in applicable if c.status == "warn"]
    if any(c.id == "CC-8" and c.status == "fail" for c in checks):
        return "D"
    if len(fails) >= 2 or coverage < 0.50:
        return "D"
    if not fails and not warns and coverage >= 0.90 and confounded_share < 0.05:
        return "A"
    if not fails and len(warns) <= 2 and coverage >= 0.75 and confounded_share < 0.25:
        return "B"
    return "C"


def grade_with_caps(checks: list[CheckOutcome], coverage: float, confounded_share: float) -> str:
    """R-5: a check that could not run caps the grade at C."""
    g = trust_grade(checks, coverage, confounded_share)
    if any(c.status == "could_not_run" for c in checks) and g in ("A", "B"):
        return "C"
    return g


def grade_reasons(checks: list[CheckOutcome], coverage: float, confounded_share: float, grade: str) -> dict:
    """"Why not A", what passed, and what would raise the grade (WS-03.b)."""
    why = [{"check": c.id, "status": c.status, "reason": c.reason} for c in checks if c.status in ("warn", "fail", "could_not_run")]
    if coverage < 0.90:
        why.append({"check": "coverage", "status": "warn", "reason": f"Valid data covers {round(coverage * 100)} % of the Region; A needs 90 %."})
    if confounded_share >= 0.05 and grade != "A":
        why.append({"check": "confounded", "status": "warn", "reason": f"{round(confounded_share * 100)} % of the change is explained by checks; A needs under 5 %."})
    passed = [c.name for c in checks if c.status == "pass"]
    na = [c.name for c in checks if c.status == "not_applicable"]
    to_a = "Already the highest grade." if grade == "A" else "To reach A: no warnings or failures, coverage of 90 % or more and under 5 % explained by checks."
    return {"why_not_a": why, "passed": passed, "not_applicable": na, "to_reach_a": to_a}
