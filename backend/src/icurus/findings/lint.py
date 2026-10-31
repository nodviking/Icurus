"""Answer lint (R-08, spec p. 12): an answer may not contain a raw float, a quantity without a unit,
or a value and range with different decimal places. Runs in tests and in the composer before
`answer_ready`."""

from __future__ import annotations

import re
from typing import Any

from icurus.findings.model import Finding
from icurus.findings.units import NO_UNIT

RAW_FLOAT = re.compile(r"(?<![\w.])-?\d+\.\d{4,}(?![\w.])")
EXPONENT = re.compile(r"\d(?:\.\d+)?[eE][+-]?\d+")
PLACEHOLDER = re.compile(r"\{f_[a-z0-9_]+\}")


def _decimals(s: str) -> int | None:
    m = re.search(r"-?[\d,]+(?:\.(\d+))?", s)
    return len(m.group(1) or "") if m else None


def lint_text(text: str) -> list[str]:
    problems = []
    for m in RAW_FLOAT.finditer(text):
        problems.append(f"raw float {m.group(0)!r}")
    for m in EXPONENT.finditer(text):
        problems.append(f"unformatted exponent {m.group(0)!r}")
    for m in PLACEHOLDER.finditer(text):
        problems.append(f"placeholder {m.group(0)} was not substituted")
    return problems


def lint_finding(f: Finding) -> list[str]:
    problems = lint_text(f.display.value) + lint_text(f.display.sentence)
    unit = f.value.unit
    if isinstance(f.value.magnitude, (int, float)) and unit not in NO_UNIT and unit != "percent":
        from icurus.findings.units import symbol

        if symbol(unit) not in f.display.value:
            problems.append(f"{f.id}: {f.display.value!r} has no unit ({unit})")
    if f.display.range:
        lo = f.display.range.split(" to ")[0]
        if _decimals(lo) != _decimals(f.display.value) and "×" not in f.display.value:
            problems.append(f"{f.id}: value {f.display.value!r} and range {f.display.range!r} differ in decimal places")
    return problems


def lint_document(doc: dict[str, Any], findings: list[Finding]) -> list[str]:
    """Every text in the document's blocks as the reader sees it (placeholders replaced by their
    finding's display value), and every finding it shows."""
    problems: list[str] = []
    texts = [doc.get("headline", "")]
    for b in doc.get("blocks", []):
        for key in ("text",):
            if isinstance(b.get(key), str):
                texts.append(b[key])
        for item in b.get("items", []) if isinstance(b.get("items"), list) else []:
            if isinstance(item, str):
                texts.append(item)
    shown = {f.id: f.display.value for f in findings}
    for t in texts:
        problems += lint_text(PLACEHOLDER.sub(lambda m: shown.get(m.group(0)[1:-1], m.group(0)), t))
    for f in findings:
        problems += lint_finding(f)
    return problems
