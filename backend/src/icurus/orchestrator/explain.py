"""Layer 4, Explain (ICU-VIS-001 §5.4) and the citation check (R-4).

The model receives the Result's values, the check outcomes and the assumptions only (R-20). It
returns sentences with the fields they cite. Every number in a sentence must equal a cited field
as it is displayed; sentences that cannot be supported are removed before display. A deterministic
answer, built from the same fields, guarantees the essential sentences even if the model fails.
"""

from __future__ import annotations

import logging
import re

from pydantic import BaseModel, Field

from icurus.engine.errors import EngineError
from icurus.orchestrator.llm import llm

log = logging.getLogger("icurus.explain")


class Sentence(BaseModel):
    text: str
    cites: list[str] = Field(default_factory=list, description="Field paths from the FIELDS list, one per number, in order")


class Explanation(BaseModel):
    sentences: list[Sentence]


def fmt_area(v: float) -> str:
    return f"{v:.2f} km²" if abs(v) < 10 else f"{v:.1f} km²"


def fmt_share(v: float) -> str:
    return "under 1 %" if 0 < v < 0.01 else f"{round(v * 100)} %"


def fields_of(r: dict) -> dict[str, dict]:
    """The citable fields: path -> {value, shown, label}."""
    v = r["values"]
    out: dict[str, dict] = {}

    def add(path, value, shown, label):
        out[path] = {"value": value, "shown": shown, "label": label}

    for key, label, f in (("after_checks_km2", "After checks", fmt_area), ("before_checks_km2", "Before checks", fmt_area), ("no_valid_data_km2", "No valid data", fmt_area), ("coverage", "Coverage", fmt_share), ("confounded_share", "Explained by checks", fmt_share)):
        if v.get(key) is not None:
            add(f"values.{key}", v[key], f(v[key]), label)
    for cid, km2 in (v.get("explained_by_check_km2") or {}).items():
        add(f"values.explained_by_check_km2.{cid}", km2, fmt_area(km2), f"Explained by {cid}")
    for c in r["checks"]:
        if c.get("affected_share") is not None and c["status"] not in ("not_applicable", "could_not_run"):
            add(f"checks.{c['id'].lower().replace('-', '')}.affected_share", c["affected_share"], fmt_share(c["affected_share"]), f"{c['id']} {c['name']}")
        add(f"checks.{c['id'].lower().replace('-', '')}.status", c["status"], c["status"].replace("_", " "), f"{c['id']} status")
    add("grade", r["grade"], r["grade"], "Trust grade (provisional)")
    return out


NUM = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)?)\s*(km²|km2|%|ha)?")


def _numbers(text: str) -> list[str]:
    return [m.group(1) for m in NUM.finditer(text)]


def cite_check(sentences: list[Sentence], fields: dict[str, dict], years: set[str]) -> list[dict]:
    """R-4: keep a sentence only if every number in it is the displayed value of a field it cites.
    The years of the periods and check identifiers (CC-2) are text, not quantities. A sentence with
    no number must cite a field or name a check or the grade; otherwise it is unsupported."""
    kept = []
    for s in sentences:
        cites = [c for c in s.cites if c in fields]
        cited_numbers = {n for c in cites for n in _numbers(fields[c]["shown"])}
        text = re.sub(r"CC-\d", "", s.text)
        nums = [n for n in _numbers(text) if n not in years]
        if any(n not in cited_numbers for n in nums):
            log.info("citation check removed: %s", s.text)
            continue
        if not nums and not cites and not re.search(r"CC-\d|grade", s.text):
            log.info("citation check removed an unsupported sentence: %s", s.text)
            continue
        kept.append({"text": s.text, "cites": [{"path": c, "label": fields[c]["label"], "value": fields[c]["value"], "shown": fields[c]["shown"]} for c in cites]})
    return kept


def deterministic(r: dict, region: str, measure: str) -> list[dict]:
    """The answer every Result gets, built from fields only: leads with the screened value, gives the
    naive value and the reason for the difference, ends with the grade (§5.4)."""
    f = fields_of(r)
    out = [{"text": f"After checks, {f['values.after_checks_km2']['shown']} of {measure} around {region}.", "cites": ["values.after_checks_km2"]}]
    expl = [(k, v) for k, v in f.items() if k.startswith("values.explained_by_check_km2.") and v["value"] > 0]
    if expl:
        out.append({"text": f"Before checks the value is {f['values.before_checks_km2']['shown']}; {f['values.confounded_share']['shown']} of that is explained by checks.", "cites": ["values.before_checks_km2", "values.confounded_share"]})
    elif "values.before_checks_km2" in f:
        out.append({"text": f"Before checks the value is {f['values.before_checks_km2']['shown']}.", "cites": ["values.before_checks_km2"]})
    for c in r["checks"]:
        if c["status"] in ("warn", "fail", "could_not_run"):
            out.append({"text": f"{c['id']}: {c['reason']}", "cites": [f"checks.{c['id'].lower().replace('-', '')}.status"]})
    out.append({"text": f"The provisional grade is {r['grade']}.", "cites": ["grade"]})
    return [{"text": s["text"], "cites": [{"path": c, "label": f[c]["label"], "value": f[c]["value"], "shown": f[c]["shown"]} for c in s["cites"]]} for s in out]


SYSTEM = """You write the answer to a satellite-data question from a computed Result. Use only the FIELDS given.
Write 2 to 4 short sentences in plain English:
1. Lead with the After checks value (the screened value).
2. State the Before checks value and why it differs, quoting the checks' reason texts.
3. End with the grade, which is provisional.
Every number you write must be copied exactly as shown in FIELDS, and the sentence must list that field's path in "cites".
Do not invent numbers, causes or context. Do not mention anything not in FIELDS."""


def explain(r: dict, question: str, region: str, measure: str) -> list[dict]:
    f = fields_of(r)
    years = {d["date"][:4] for d in r.get("evidence", {}).get("data", []) if d.get("date")}
    listing = "\n".join(f"{p} = {v['shown']}  ({v['label']})" for p, v in f.items())
    reasons = "\n".join(f"{c['id']} {c['status']}: {c['reason']}" for c in r["checks"])
    user = f"Question: {question}\nRegion: {region}\nMeasure: {measure}\nFIELDS:\n{listing}\nCHECK REASONS:\n{reasons}"
    try:
        out = llm().structured(SYSTEM, user, Explanation, "explain")
        kept = cite_check(out.sentences, f, years)
    except EngineError as e:
        log.warning("explain fell back to the deterministic answer: %s", e.message)
        kept = []
    lead_ok = kept and any(c["path"] == "values.after_checks_km2" for c in kept[0]["cites"])
    grade_ok = any(c["path"] == "grade" for s in kept for c in s["cites"])
    if not lead_ok or not grade_ok:
        return deterministic(r, region, measure)
    return kept
