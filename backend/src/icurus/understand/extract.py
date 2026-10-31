"""The Understand step (spec p. 29 §8.3, p. 54 §18.1): one strict-schema call that says what is
asked, about what, where and when, without naming tools; then measurand validation and the
Thread's follow-up context."""

from __future__ import annotations

import json
from datetime import datetime

from icurus.capabilities.vocab import MEASURANDS, OBJECTS
from icurus.llm.gateway import Gateway
from icurus.llm.prompts import UNDERSTAND
from icurus.understand.context import apply_context
from icurus.understand.measurands import canonical
from icurus.understand.schema import Ask, ResearchIntent


def user_message(question: str, now: datetime, tz: str, thread_state: dict | None, project_targets: list[dict], project_context: str | None = None) -> str:
    """Variable data only; the system prompt stays byte-identical for cached input pricing."""
    last = (thread_state or {}).get("research") or {}
    parts = [
        f"Question: {question}",
        f"Today: {now.date().isoformat()} (time zone {tz})",
        "Thread context: " + (json.dumps({"last_intent": _summary(last.get("intent")), "last_targets": [t.get("name") for t in last.get("targets", [])]}) if last else "none"),
        "Project targets: " + (", ".join(f"{t['name']} ({t['frame']})" for t in project_targets) if project_targets else "none"),
        "Measurands: " + ", ".join(MEASURANDS),
    ]
    if project_context:
        parts.insert(3, f"Project: {project_context}")
    return "\n".join(parts)


def _summary(intent: dict | None) -> dict | None:
    if not intent:
        return None
    return {"kind": intent.get("kind"), "asks": [{k: a.get(k) for k in ("operation", "measurand", "object")} for a in intent.get("asks", [])], "time": (intent.get("time") or {}).get("text")}


def normalise(intent: ResearchIntent) -> ResearchIntent:
    """Measurands from the list; an ask with none becomes an explanation (p. 66)."""
    asks = []
    notes = list(intent.assumptions)
    target_names = {t.text.strip().lower() for t in intent.targets}
    for a in intent.asks:
        m = canonical(a.measurand)
        obj = a.object
        if obj:
            clean = obj.strip().lower().replace(" ", "_").replace("-", "_")
            if obj.strip().lower() in target_names or clean not in OBJECTS:
                # If target was accidentally placed in object or object is not a recognized domain object
                matched = next((o for o in OBJECTS if o == clean or o in clean or clean in o), None)
                obj = matched
            else:
                obj = clean
        if m is None:
            asks.append(Ask(operation="explain", measurand=a.measurand, object=obj, sub_question=a.sub_question))
            notes.append(f"\"{a.measurand}\" is not a quantity ICURUS measures; it is explained instead")
        else:
            asks.append(a.model_copy(update={"measurand": m, "object": obj}))
    return intent.model_copy(update={"asks": asks, "assumptions": notes})



async def understand(
    question: str,
    gw: Gateway,
    now: datetime,
    tz: str = "UTC",
    thread_state: dict | None = None,
    project_targets: list[dict] | None = None,
    mode: str = "base",
    answer_id: str | None = None,
    project_context: str | None = None,
) -> ResearchIntent:
    intent = await gw.structured("understand", UNDERSTAND, user_message(question, now, tz, thread_state, project_targets or [], project_context), ResearchIntent, mode=mode, answer_id=answer_id)
    return apply_context(normalise(intent), thread_state)
