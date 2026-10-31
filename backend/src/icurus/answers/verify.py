"""Numeric and comparative verification of narrated text (spec p. 52 §17.3).

1. Numbers: any digit sequence outside a placeholder must equal a finding's display string, or a
   date or count in the intent; otherwise the sentence is rewritten once, then dropped.
2. Comparatives: words such as "higher", "record", "doubled" must sit in a sentence that cites a
   finding that compares (kind comparison, or a trend, anomaly or rank finding). Explanations have
   no findings to compare, so this rule applies only to answers from data.

The narrator writes light Markdown, so text is checked one unit at a time (a sentence, a heading or
a table row), and the markup and the line breaks around units are kept.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from icurus.findings.model import Finding

PLACEHOLDER = re.compile(r"\{(f_[a-z0-9_]+)\}")
NUMBER = re.compile(r"(?<![\w{])[-+]?\d[\d,]*(?:\.\d+)?(?![\w}])")
SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"(])")
COMPARATIVES = re.compile(r"\b(higher|lower|more than|less than|record|doubled|halved|tripled|increas\w*|decreas\w*|rose|fell|warmer|colder|stronger|weaker|larger|smaller|faster|slower|exceed\w*|above|below)\b", re.IGNORECASE)
LINE = re.compile(r"(\s*\n\s*)")
SPACED = re.compile(r"((?<=[.!?])[ \t]+(?=[A-Z\"(*]))")
MARKER = re.compile(r"^(?:#{1,4}\s+|[-*+]\s+|\d{1,2}[.)]\s+)")
RANGE_WORDS = re.compile(r"\brange\s+(?:is\s+|of\s+|from\s+|between\s+)?$")
COMPARING = ("trend", "departure", "anomaly", "rank", "change", "difference", "chance the trend")


@dataclass
class Check:
    ok: bool
    problems: list[str]


def split_sentences(text: str) -> list[str]:
    return [s for s in SENTENCE.split(text.strip()) if s.strip()]


def _line_units(line: str, sep: str) -> list[tuple[str, str]]:
    if not line.strip():
        return []
    if line.startswith("|"):
        return [(line, sep)]
    marker = MARKER.match(line)  # "1. Five" is one unit, not a sentence "1."
    prefix = marker.group(0) if marker else ""
    pieces = SPACED.split(line[len(prefix) :])
    pieces[0] = prefix + pieces[0]
    units = [(pieces[i], pieces[i + 1]) for i in range(0, len(pieces) - 1, 2)]
    return [*units, (pieces[-1], sep)]


def take_units(buf: str, final: bool = False) -> tuple[list[tuple[str, str]], str]:
    """The complete (text, separator) units of a stream's buffer, and the unfinished remainder."""
    parts = LINE.split(buf)
    if not final and len(parts) >= 3 and not parts[-1]:  # the line break may still grow
        parts[-3:] = [parts[-3] + parts[-2]]
    units = [u for i in range(0, len(parts) - 1, 2) for u in _line_units(parts[i], "\n\n" if parts[i + 1].count("\n") > 1 else "\n")]
    tail = parts[-1]
    if final:
        return [*units, *_line_units(tail, "")], ""
    if tail.startswith("|") or LINE.search(tail):
        return units, tail
    pieces = SPACED.split(tail)
    return [*units, *((pieces[i], pieces[i + 1]) for i in range(0, len(pieces) - 1, 2) if pieces[i].strip())], pieces[-1]


def is_cut_off(unit: str) -> bool:
    """Prose that stops without closing its sentence: the model ran out of tokens."""
    unit = unit.strip().replace("*", "")
    return bool(unit) and not unit.startswith(("#", "|")) and not MARKER.match(unit) and unit[-1] not in ".!?:)\"”’"


def split_headline(text: str) -> tuple[str, str]:
    """The first prose sentence, in plain text, and the rest of the text with its layout."""
    units, _ = take_units(text, final=True)
    first = next((i for i, (u, _) in enumerate(units) if not u.startswith(("#", "|"))), 0)
    head = MARKER.sub("", units[first][0]).replace("**", "").strip()
    return head, "".join(u + sep for i, (u, sep) in enumerate(units) if i != first).strip()


def allowed_numbers(findings: list[Finding], intent_texts: list[str]) -> set[str]:
    nums: set[str] = set()
    for f in findings:
        for s in (f.title, f.display.value, f.display.range or "", f.display.sentence):
            nums |= {n.replace(",", "") for n in NUMBER.findall(s)}
    for t in intent_texts:
        nums |= {n.replace(",", "") for n in NUMBER.findall(t)}
    return nums


def check_sentence(sentence: str, findings: dict[str, Finding], allowed: set[str], comparatives: bool = True) -> Check:
    problems = []
    sentence = MARKER.sub("", sentence.strip())
    refs = PLACEHOLDER.findall(sentence)
    for r in refs:
        if r not in findings:
            problems.append(f"unknown placeholder {r}")
    for m in PLACEHOLDER.finditer(sentence):  # the placeholder prints its own unit and wording
        if m.group(1) in findings:
            shown = findings[m.group(1)].display.sentence.lower()
            lead, tail = shown.split()[0], re.sub(r"^[^a-z]*\d[\d,.]*\S*\s*", "", shown).split()
            before, after = sentence[: m.start()].replace("*", "").lower().rstrip(), sentence[m.end() :].replace("*", "").lower().lstrip()
            ends = [" ".join(tail[i:]) for i in range(len(tail))]
            if any(after.startswith(e) for e in ends) or (lead.isalpha() and before.endswith(lead)) or before.endswith(shown):
                problems.append(f"{m.group(1)} repeats the words it prints")
            if RANGE_WORDS.search(before):
                problems.append(f"{m.group(1)} is the value, not its range")
    bare = PLACEHOLDER.sub(" ", sentence)
    for n in NUMBER.findall(bare):
        if n.replace(",", "") not in allowed:
            problems.append(f"number {n} is not a finding")
    if comparatives and COMPARATIVES.search(bare):
        cited = [findings[r] for r in refs if r in findings]
        if not any(f.kind == "comparison" or any(w in f.title.lower() for w in COMPARING) for f in cited):
            problems.append(f"comparative {COMPARATIVES.search(bare).group(0)!r} without a comparing finding")
    return Check(not problems, problems)


def substitute(text: str, findings: dict[str, Finding]) -> str:
    return PLACEHOLDER.sub(lambda m: findings[m.group(1)].display.sentence if m.group(1) in findings else m.group(0), text)
