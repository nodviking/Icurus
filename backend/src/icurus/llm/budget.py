"""Per-answer language model budget (spec p. 33 Table 17): calls and the token ceiling of the mode
(Q-1: the ceiling is a hard limit). A call that would pass the ceiling is refused; the composer then
falls back to deterministic text."""

from __future__ import annotations

from typing import Any

from icurus.engine.errors import EngineError
from icurus.llm.gateway import Gateway, estimate_tokens
from icurus.llm.prompts import PURPOSES


class BudgetedGateway:
    def __init__(self, gateway: Gateway, token_ceiling: int, max_calls: int) -> None:
        self.g, self.ceiling, self.max_calls = gateway, token_ceiling, max_calls
        self.tokens = 0
        self.calls = 0
        self.log: list[dict[str, Any]] = []

    def _check(self, purpose: str, system: str, user: str, max_out: int | None) -> int:
        est = estimate_tokens(system, user) + (max_out or PURPOSES[purpose].max_out)
        if self.calls + 1 > self.max_calls:
            raise EngineError("budget_exceeded", f"The answer has used its {self.max_calls} language model calls.")
        if self.tokens + est > self.ceiling:
            raise EngineError("budget_exceeded", f"The answer would pass its {self.ceiling:,} token ceiling.")
        return est

    def _rec(self, purpose: str, est: int) -> None:
        self.calls += 1
        self.tokens += est
        self.log.append({"purpose": purpose, "tokens_estimate": est})

    async def structured(self, purpose, system, user, schema, **kw):
        est = self._check(purpose, system, user, kw.get("max_out"))
        out = await self.g.structured(purpose, system, user, schema, **kw)
        self._rec(purpose, est)
        return out

    async def stream_text(self, purpose, system, user, **kw):
        est = self._check(purpose, system, user, kw.get("max_out"))
        self._rec(purpose, est)
        async for part in self.g.stream_text(purpose, system, user, **kw):
            yield part

    def calls_left(self) -> int:
        return self.max_calls - self.calls

    def usage(self) -> dict[str, int]:
        return {"llm_calls": self.calls, "llm_tokens_estimate": self.tokens, "llm_token_ceiling": self.ceiling, "llm_call_limit": self.max_calls}
