"""The deterministic answer composer (spec p. 52 to 53, N-04): an answer document built from the
fact sheet without the language model, used when narration is unavailable or over budget. Base:
headline, one KPI row, a one-line method, follow-ups. Mild: headline, "Answer", "In context" and
"How we know". The narrator (WP-16) writes the prose; this writes every number through findings.
"""

from __future__ import annotations

from typing import Any

from icurus.findings.model import TAG_LABELS, Finding


def _kpis(findings: list[Finding], n: int) -> list[Finding]:
    shown = [f for f in findings if f.kind in ("quantity", "category") and f.validity.status != "fail"]
    return shown[:n]


def headline(question: str, findings: list[Finding], unavailable: list[str]) -> str:
    top = _kpis(findings, 1)
    if top:
        f = top[0]
        return f"{f.title}: {f.display.sentence}."
    if unavailable:
        return "ICURUS could not answer this with the data it can reach right now."
    return "Here is what ICURUS found."


def compose(question: str, mode: str, findings: list[Finding], method: str, sources: list[dict[str, str]], gaps: list[str], assumptions: list[str], follow_ups: list[str], context: list[Finding] | None = None, upgrade: str | None = None, visuals: list | None = None) -> dict[str, Any]:
    blocks: list[dict[str, Any]] = []
    vis = list(visuals or [])
    main = _kpis(findings, 3 if mode == "base" else 4)
    if mode != "base":
        blocks.append({"type": "heading", "text": "Answer"})
    if main:
        blocks.append({"type": "kpi_row", "items": [{"finding": f.id} for f in main]})
        sentence = " ".join(f"{f.title} was {{{f.id}}}" + (f", {f.display.words}" if f.display.words else "") + (" (with a caveat)" if f.validity.status == "warn" else "") + "." for f in main[:2])
        blocks.append({"type": "paragraph", "text": sentence, "refs": [f.id for f in main[:2]]})
    if vis:
        blocks.append({"type": "visual", "visual": vis.pop(0).id})
    if mode != "base" and context:
        ctx = _kpis(context, 2)
        if ctx:
            blocks.append({"type": "heading", "text": "In context"})
            blocks.append({"type": "paragraph", "text": " ".join(f"{f.title}: {{{f.id}}}." for f in ctx), "refs": [f.id for f in ctx]})
    for v in vis:
        blocks.append({"type": "visual", "visual": v.id})
    if mode != "base":
        blocks.append({"type": "heading", "text": "How we know"})
    tags = sorted({TAG_LABELS[f.provenance.tag] for f in main})
    blocks.append({"type": "method_note", "text": method + (f" Values are {', '.join(t.lower() for t in tags)}." if tags else "")})
    lims = list(gaps) + [f"Assumption: {a}" for a in assumptions]
    if lims:
        blocks.append({"type": "limitations", "items": lims})
    if sources:
        blocks.append({"type": "sources", "items": sources})
    ups = list(follow_ups)
    if upgrade:
        ups.insert(0, upgrade)
    if ups:
        blocks.append({"type": "follow_ups", "items": ups})
    return {"headline": headline(question, findings, gaps), "blocks": blocks}
