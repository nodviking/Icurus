"""Follow-ups (spec p. 53 §17.6): the Thread keeps the last intent, targets and findings in
`threads.state["research"]`; "and in 2019?" reuses the target and the asks."""

from __future__ import annotations

from icurus.understand.schema import ResearchIntent, Target


def remember(state: dict | None, intent: ResearchIntent, targets: list[dict], finding_ids: list[str]) -> dict:
    s = dict(state or {})
    s["research"] = {"intent": intent.model_dump(mode="json"), "targets": targets, "findings": finding_ids}
    return s


def apply_context(intent: ResearchIntent, state: dict | None) -> ResearchIntent:
    last = (state or {}).get("research")
    if not last or intent.kind == "out_of_scope":
        return intent
    prev = ResearchIntent.model_validate(last["intent"])
    update: dict = {}
    notes = list(intent.assumptions)
    if not intent.targets and prev.targets:
        update["targets"] = [Target.model_validate(t.model_dump()) for t in prev.targets]
        notes.append("Same place as the previous question: " + ", ".join(t.text for t in prev.targets))
    if not intent.asks and prev.asks:
        update["asks"] = prev.asks
        update["kind"] = prev.kind
        notes.append("Same quantities as the previous question")
    if update:
        update["assumptions"] = notes
        return intent.model_copy(update=update)
    return intent
