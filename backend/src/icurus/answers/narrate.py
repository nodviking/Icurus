"""Narration with a locked fact sheet (spec p. 52 to 53 §17.2 to §17.6, prompt §18.3).

One `narrate` call per section, streamed: each sentence is checked as soon as it is complete and
sent (`answer_delta`, placeholders already substituted) only if it passes. Sentences that fail are
rewritten once with a stricter instruction after the section, then dropped if they fail again.
Sections come from the mode's template (`prompts.SECTIONS`), and the narrator lays out each one in
light Markdown. The text stored in the document keeps its placeholders.
"""

from __future__ import annotations

import logging
from typing import Any

from icurus.answers.document import (
    AnswerDocument,
    FollowUps,
    Heading,
    KpiItem,
    KpiRow,
    Limitations,
    MethodNote,
    Paragraph,
    Source,
    Sources,
    VisualBlock,
)
from icurus.answers.verify import (
    PLACEHOLDER,
    allowed_numbers,
    check_sentence,
    is_cut_off,
    split_headline,
    substitute,
    take_units,
)
from icurus.capabilities.select import Selection
from icurus.conversation.modes import Mode
from icurus.engine.errors import EngineError
from icurus.findings.model import FactSheet, Finding
from icurus.llm.prompts import EXPLAIN, EXPLAIN_SECTIONS, NARRATE, SECTIONS, Section
from icurus.understand.schema import ResearchIntent

log = logging.getLogger("icurus.answers")
STRICT = "Rewrite this one sentence. Keep any Markdown marker at its start. Use only the facts listed and their placeholders for every number. Do not compare unless a listed fact is a comparison. If you cannot, reply with nothing."
KIND_WORDS = {"model": "specialist model", "algorithm": "scientific calculation", "data": "data source", "composite": "combined method"}
KPIS = {"base": 3, "mild": 4, "deep": 8}
REWRITE_TOKENS = 320  # the model's reasoning counts against this too
WRITTEN_CHARS = 2400  # how much of the earlier sections a section sees, so that it does not repeat them


def _user(intent: ResearchIntent, section: str, gaps: list[str], written: str = "") -> str:
    asks = "; ".join(f"{a.operation} {a.measurand}" + (f" of {a.object}" if a.object else "") for a in intent.asks)
    lines = [f"Question: {intent.question}", f"Kind: {intent.kind}", f"Asks: {asks or 'none'}", f"Section: {section}"]
    if gaps:
        lines.append("Could not be done: " + "; ".join(gaps))
    if written:
        lines.append("Already written:\n" + written[-WRITTEN_CHARS:])
    return "\n".join(lines)


def methods_used(sel: Selection | None) -> str:
    """What produced the facts, so the narrator can name the calculations and models behind them."""
    if sel is None:
        return ""
    caps = {cap.id: cap for c in [*sel.choice.values(), *sel.context_chains] for cap in c.caps}
    return "\n".join(f"- {cap.title} ({KIND_WORDS[cap.kind]}): {cap.summary}" for cap in caps.values())


def follow_ups(sel: Selection | None, intent: ResearchIntent, limit: int = 3) -> list[str]:
    """From high-ranked chains that were not used, so every suggestion is answerable (p. 53 §17.6)."""
    if sel is None:
        return []
    used = {c.root.signature() for c in [*sel.choice.values(), *sel.context_chains]}
    place = intent.targets[0].text if intent.targets else ""
    out = []
    for chains in sel.shortlist.values():
        for c in chains:
            if c.root.signature() in used:
                continue
            text = f"{c.root.cap.title}" + (f" for {place}" if place else "")
            if text not in out:
                out.append(text)
    return out[:limit]


async def _section(gw, intent, mode: Mode, section: Section, sheet: FactSheet, ids: list[str] | None, findings: dict[str, Finding], allowed: set[str], events, answer_id, methods: str, later: int, written: str = "") -> tuple[str, list[str]]:
    """Returns the verified text with placeholders, and the references it uses. `later` calls stay
    reserved for the sections still to come, so that rewrites cannot use them up."""
    name = section.name.replace("_", " ")
    explanation = explanatory_only(intent)
    if explanation:
        system = EXPLAIN.format(section=name, audience=intent.audience, brief=section.brief)
    else:
        facts = sheet.for_prompt(ids) or "(no facts)"
        if methods:
            facts += "\nMethods used:\n" + methods
        system = NARRATE.format(section=name, audience=intent.audience, brief=section.brief, fact_sheet_slice=facts)
    buf = ""
    slots: list[list[str | None]] = []  # [text, separator]; None until rewritten, so the order holds
    failed: list[tuple[int, str]] = []

    def publish(text: str, sep: str) -> None:
        if events is not None:
            events.publish("answer_delta", section=section.name, text=substitute(text, findings) + sep)

    def accept(sentence: str, sep: str) -> None:
        c = check_sentence(sentence, findings, allowed, comparatives=not explanation)
        slots.append([sentence if c.ok else None, sep])
        if c.ok:
            publish(sentence, sep)
        else:
            failed.append((len(slots) - 1, sentence))
            log.info("narration sentence held back: %s", "; ".join(c.problems))

    async for part in gw.stream_text("narrate", system, _user(intent, section.name, sheet.gaps, written), mode=mode.name, answer_id=answer_id, max_out=section.max_out):
        buf += part
        units, buf = take_units(buf)  # the unfinished remainder is kept exactly as it arrived
        for text, sep in units:
            accept(text.strip(), sep)
    for text, sep in take_units(buf, final=True)[0]:
        if is_cut_off(text):
            log.info("narration sentence dropped: cut off at the token limit")
        else:
            accept(text.strip(), sep)
    calls_left = getattr(gw, "calls_left", None)
    for i, s in failed:  # one stricter rewrite, then drop
        if calls_left is not None and calls_left() <= later:
            break
        try:
            text = "".join([p async for p in gw.stream_text("narrate", system + "\n" + STRICT, f"Sentence: {s}", mode=mode.name, answer_id=answer_id, max_out=REWRITE_TOKENS)]).strip()
        except EngineError:
            break
        if text and not is_cut_off(text) and check_sentence(text, findings, allowed, comparatives=not explanation).ok:
            slots[i][0] = text
            publish(text, slots[i][1])
    body = ""
    for text, sep in slots:
        if text is not None:
            body += text + sep
        elif "\n" in sep:  # a dropped sentence that ended a line still ends it
            body = body.rstrip(" ") + (sep if not body.endswith("\n") else "")
    body = body.strip()
    return body, sorted(set(PLACEHOLDER.findall(body)))


async def narrate_document(*, intent: ResearchIntent, mode: Mode, sheet: FactSheet, context: list[Finding], method: str, sources: list[dict], events, gateway, upgrade: str | None, selection: Selection | None, visuals: list | None = None, answer_id: str | None = None, **_: Any) -> dict:
    """The answer document's blocks from the narrator. Raises EngineError when the model is not
    available, so the caller composes deterministically instead."""
    if gateway is None:
        raise EngineError("model_unavailable", "No language model for narration.")
    all_findings = {f.id: f for f in [*sheet.findings, *context]}
    methods = methods_used(selection)
    allowed = allowed_numbers(list(all_findings.values()), [intent.question, intent.time.text, methods, *sheet.assumptions, *sheet.gaps, *(t.text for t in intent.targets)])
    explanation = explanatory_only(intent)
    sections = EXPLAIN_SECTIONS["base" if mode.name == "base" else "mild"] if explanation else SECTIONS[mode.name]
    if not context:
        sections = [s for s in sections if s.name != "in_context"]
    blocks: list[Any] = []
    headline = ""
    shown = [f for f in sheet.findings if f.kind in ("quantity", "category") and f.validity.status != "fail"]
    vis = list(visuals or [])
    cut_short = False
    written = ""
    for i, section in enumerate(sections):
        in_context = section.name == "in_context"
        ids = [f.id for f in context] if in_context else None
        slice_sheet = sheet if not in_context else FactSheet(findings=context, assumptions=[], gaps=[])
        try:
            text, refs = await _section(gateway, intent, mode, section, slice_sheet, ids, all_findings, allowed, events, answer_id, methods, len(sections) - i - 1, written)
        except EngineError as e:
            if not headline:
                raise
            log.info("narration stopped at %s (%s); keeping the sections already written", section.name, e.code)
            cut_short = True
            break
        if not text:
            continue
        written += text + "\n\n"
        if i == 0:
            headline, text = split_headline(text)
            headline = substitute(headline, all_findings)
        if section.heading:
            blocks.append(Heading(text=section.heading))
        if i == 0 and shown and not explanation:
            blocks.append(KpiRow(items=[KpiItem(finding=f.id) for f in shown[: KPIS[mode.name]]]))
        if text:
            blocks.append(Paragraph(text=text, refs=refs))
        if vis and not explanation:
            blocks.append(VisualBlock(visual=vis.pop(0).id))
    if not headline:
        raise EngineError("narration_empty", "The narrator produced no verified sentence.")
    for v in vis:
        blocks.append(VisualBlock(visual=v.id))
    if not explanation:
        blocks.append(MethodNote(text=method))
    lims = list(sheet.gaps) + [f"Assumption: {a}" for a in sheet.assumptions]
    if cut_short:
        lims.append("The language model stopped before the whole answer was written, so some sections are missing.")
    if lims:
        blocks.append(Limitations(items=lims))
    if sources:
        blocks.append(Sources(items=[Source(**s) for s in sources]))
    ups = follow_ups(selection, intent)
    if upgrade:
        ups.insert(0, upgrade)
    if ups:
        blocks.append(FollowUps(items=ups))
    doc = AnswerDocument(answer_id=answer_id or "", mode=mode.name, status="composing", headline=headline, blocks=blocks, label="Explanation" if explanation else None)
    return {k: v for k, v in doc.as_json().items() if k in ("headline", "blocks", "label")}


def explanatory_only(intent: ResearchIntent) -> bool:
    return intent.kind == "explanatory"
