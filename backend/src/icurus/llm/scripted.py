"""Test doubles for the language model.

`LLM` and `ScriptedLLM` are the synchronous interface of the land orchestrator (moved here from
`orchestrator/llm.py`, which re-exports them). `RecordedTransport` replays recorded provider
replies through the real gateway, so scheduling, strict schemas and `llm_calls` are exercised
without a network or a key.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

from icurus.engine.errors import EngineError
from icurus.llm.gateway import RateLimited, Reply

T = TypeVar("T", bound=BaseModel)


class LLM(Protocol):
    def structured(self, system: str, user: str, schema: type[T], purpose: str) -> T: ...


class ScriptedLLM:
    """For tests: returns prepared replies in order, keyed by purpose."""

    def __init__(self, replies: dict[str, list[dict]]):
        self.replies = {k: list(v) for k, v in replies.items()}
        self.calls: list[tuple[str, str]] = []

    def structured(self, system: str, user: str, schema: type[T], purpose: str) -> T:
        self.calls.append((purpose, user))
        queue = self.replies.get(purpose) or []
        if not queue:
            raise EngineError("model_unavailable", f"No scripted reply for {purpose}.")
        return schema.model_validate(queue.pop(0))


class RecordedTransport:
    """Replays replies keyed by the JSON schema name (structured) or "text" (streamed).

    A reply is a dict: {"content": str | dict, "tokens_in": int, "tokens_out": int, "headers": {}},
    or {"rate_limited": seconds} to answer HTTP 429 once."""

    def __init__(self, replies: dict[str, list[dict[str, Any]]]):
        self.replies = {k: list(v) for k, v in replies.items()}
        self.bodies: list[dict[str, Any]] = []

    @classmethod
    def from_file(cls, path: str | Path) -> RecordedTransport:
        return cls(json.loads(Path(path).read_text()))

    def _next(self, key: str) -> dict[str, Any]:
        queue = self.replies.get(key) or []
        if not queue:
            raise EngineError("model_unavailable", f"No recorded reply for {key}.")
        return queue.pop(0)

    async def create(self, body: dict[str, Any]) -> Reply:
        self.bodies.append(body)
        key = body.get("response_format", {}).get("json_schema", {}).get("name", "text")
        r = self._next(key)
        if "rate_limited" in r:
            raise RateLimited(float(r["rate_limited"]), {"retry-after": str(r["rate_limited"])})
        content = r["content"] if isinstance(r["content"], str) else json.dumps(r["content"])
        return Reply(content, r.get("tokens_in", 0), r.get("tokens_out", 0), r.get("headers", {}))

    async def stream(self, body: dict[str, Any]) -> AsyncIterator[str | Reply]:
        self.bodies.append(body)
        r = self._next("text")
        for part in r["parts"]:
            yield part
        yield Reply("", r.get("tokens_in", 0), r.get("tokens_out", 0), {})
