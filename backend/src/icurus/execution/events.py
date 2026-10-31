"""Execution and answer events (spec p. 36 Table 18) on the Project WebSocket. Events of a private
Thread carry `"to": owner_id`, so they reach only the owner (as the existing message events do).
The land run events (job_*, step_*, check_finished, layer_ready) are unchanged."""

from __future__ import annotations

from typing import Any

from icurus.core.events import broker

# Table 18 event names and the payload fields each carries (besides type, answer_id and to)
EVENTS: dict[str, tuple[str, ...]] = {
    "intent_ready": ("summary", "assumptions"),
    "plan_ready": ("plan", "budget", "reasons", "cost", "time_s"),
    "task_started": ("task_id", "title", "kind", "host"),
    "task_progress": ("task_id", "title", "progress", "message"),
    "task_finished": ("task_id", "title", "host"),
    "task_failed": ("task_id", "title", "host", "message"),
    "worker_state": ("worker_id", "state"),
    "finding_ready": ("finding_id", "headline"),
    "visual_ready": ("visual_id",),
    "answer_delta": ("section", "text"),
    "answer_ready": (),
    "answer_failed": ("reason", "kept"),
}


class AnswerEvents:
    def __init__(self, project_id: str, answer_id: str, thread_id: str | None = None, private_to: str | None = None) -> None:
        self.project_id, self.answer_id, self.thread_id, self.private_to = project_id, answer_id, thread_id, private_to

    def publish(self, type_: str, **payload: Any) -> dict[str, Any]:
        if type_ not in EVENTS:
            raise ValueError(f"{type_} is not a Table 18 event")
        missing = [k for k in EVENTS[type_] if k not in payload]
        if missing:
            raise ValueError(f"{type_} needs {', '.join(missing)}")
        ev = {"type": type_, "answer_id": self.answer_id, **payload}
        if self.thread_id:
            ev["thread"] = self.thread_id
        if self.private_to:
            ev["to"] = self.private_to
        broker.publish(self.project_id, ev)
        return ev

    def executor_emit(self, e: dict[str, Any]) -> None:
        """Adapter for the executor's task events."""
        t = e["type"]
        fields = {"task_id": e["task_id"], "title": e.get("title", e.get("capability", "")), "host": e.get("host", "backend")}
        if t == "task_started":
            self.publish(t, **fields, kind=e.get("kind"))
        elif t == "task_finished":
            self.publish(t, **fields, cached=e.get("cached", False), seconds=e.get("seconds"))
        elif t == "task_failed":
            self.publish(t, **fields, message=e.get("message", ""))
        elif t == "task_progress":
            self.publish(t, task_id=e["task_id"], title=fields["title"], progress=e.get("progress", 0.0), message=e.get("message", ""))


def worker_state(project_id: str, worker_id: str, state: str) -> None:
    """A worker's state change, for the Status page and Plan sheet warnings (not private)."""
    broker.publish(project_id, {"type": "worker_state", "worker_id": worker_id, "state": state})
