"""The LLM gateway (spec p. 15 to 17, p. 34 §9.6, p. 54 Table 32).

`structured()` asks for JSON under a strict schema (constrained decoding) with the reasoning
effort and output budget of its purpose; `stream_text()` streams narration. Strict schemas are
never combined with streaming or tools (p. 11 Table 1). Every call waits for the token scheduler
and is recorded in `llm_calls`. On HTTP 429 the gateway waits a short `retry-after` and retries once; a long one fails the call at
once, because a wait of minutes looks to the reader like a hang.
Logs carry purpose, model, tokens and latency only, never prompt text.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from icurus.core.config import settings
from icurus.engine.errors import EngineError
from icurus.llm.prompts import PURPOSES
from icurus.llm.scheduler import MemoryStore, RedisStore, TokenScheduler
from icurus.llm.strict import strict_schema

log = logging.getLogger("icurus.llm")
T = TypeVar("T", bound=BaseModel)
GROQ_BASE = "https://api.groq.com/openai/v1"
OPENAI_BASE = "https://api.openai.com/v1"


class RateLimited(Exception):
    def __init__(self, retry_after: float, headers: dict[str, str] | None = None):
        super().__init__(f"rate limited, retry after {retry_after} s")
        self.retry_after = retry_after
        self.headers = headers or {}


class TransportError(Exception):
    pass


@dataclass
class Reply:
    content: str
    tokens_in: int
    tokens_out: int
    headers: dict[str, str]


class Transport(Protocol):
    async def create(self, body: dict[str, Any]) -> Reply: ...
    def stream(self, body: dict[str, Any]) -> AsyncIterator[str | Reply]: ...


class GroqTransport:
    """OpenAI-compatible client against Groq. Raw responses give the rate limit headers."""

    def __init__(self, api_key: str, base_url: str = GROQ_BASE, timeout: float = 60) -> None:
        from openai import AsyncOpenAI

        self.client = AsyncOpenAI(api_key=api_key, base_url=base_url, timeout=timeout, max_retries=0)

    async def create(self, body: dict[str, Any]) -> Reply:
        from openai import APIConnectionError, APIStatusError, RateLimitError

        try:
            raw = await self.client.chat.completions.with_raw_response.create(**body)
        except RateLimitError as e:
            h = dict(e.response.headers) if e.response is not None else {}
            raise RateLimited(float(h.get("retry-after", "8")), h) from e
        except (APIConnectionError, APIStatusError) as e:
            raise TransportError(str(e)) from e
        r = raw.parse()
        u = r.usage
        return Reply(r.choices[0].message.content or "", getattr(u, "prompt_tokens", 0) or 0, getattr(u, "completion_tokens", 0) or 0, dict(raw.headers))

    async def stream(self, body: dict[str, Any]) -> AsyncIterator[str | Reply]:
        from openai import RateLimitError

        try:
            chunks = await self.client.chat.completions.create(**body, stream=True, stream_options={"include_usage": True})
        except RateLimitError as e:
            h = dict(e.response.headers) if e.response is not None else {}
            raise RateLimited(float(h.get("retry-after", "8")), h) from e
        tin = tout = 0
        async for c in chunks:
            if c.choices and c.choices[0].delta and c.choices[0].delta.content:
                yield c.choices[0].delta.content
            if getattr(c, "usage", None):
                tin, tout = c.usage.prompt_tokens or 0, c.usage.completion_tokens or 0
        yield Reply("", tin, tout, {})


# Waiting out a short limit is invisible to the reader; a limit of minutes would look like a hang
MAX_RATE_LIMIT_WAIT_S = 20


def busy(retry_after: float) -> EngineError:
    when = "in a minute" if retry_after <= 90 else f"in about {round(retry_after / 60)} minutes"
    return EngineError("provider_busy", f"The language model is at its rate limit. Try again {when}.", recovery=f"Try again {when}.", retry_after=int(retry_after))


def estimate_tokens(*texts: str) -> int:
    return sum(len(t) for t in texts) // 4 + 16


async def record_call(row: dict[str, Any]) -> None:
    """One row in llm_calls per call (spec p. 34); a failure to record never fails the answer."""
    try:
        from icurus.db.models import LlmCall
        from icurus.db.session import maker

        async with maker()() as db:
            db.add(LlmCall(**row))
            await db.commit()
    except Exception:
        log.warning("llm call %s not recorded", row.get("purpose"), exc_info=True)


class Gateway:
    def __init__(
        self,
        transport: Transport,
        scheduler: TokenScheduler,
        model: str,
        recorder: Callable[[dict[str, Any]], Awaitable[None]] = record_call,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.transport, self.scheduler, self.model = transport, scheduler, model
        self.recorder, self.sleep = recorder, sleep

    def _body(self, purpose: str, system: str, user: str, model: str | None, effort: str | None, max_out: int | None) -> tuple[dict[str, Any], int]:
        p = PURPOSES.get(purpose)
        if p is None:
            raise ValueError(f"unknown LLM purpose {purpose!r}")
        max_out = max_out or p.max_out
        chosen_model = model or self.model
        eff = effort or p.effort
        body = {
            "model": chosen_model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_completion_tokens": max_out,
            "temperature": 0,
        }
        if eff and any(m in chosen_model.lower() for m in ("gpt-oss", "o1", "o3")):
            body["reasoning_effort"] = eff
        return body, estimate_tokens(system, user) + max_out

    async def _send(self, body: dict[str, Any], grant_estimate: int, purpose: str, mode: str, answer_id: str | None) -> Reply:
        grant = await self.scheduler.acquire(body["model"], grant_estimate, mode)
        t0 = time.monotonic()
        status = "ok"
        reply: Reply | None = None
        try:
            for attempt in range(2):
                try:
                    reply = await self.transport.create(body)
                    return reply
                except RateLimited as e:
                    if attempt == 0 and e.retry_after <= MAX_RATE_LIMIT_WAIT_S:
                        log.info("llm %s: 429, waiting %.1f s", purpose, e.retry_after)
                        await self.sleep(e.retry_after)
                        continue
                    status = "rate_limited"
                    raise busy(e.retry_after) from e
                except TransportError as e:
                    status = "error"
                    raise EngineError("model_unavailable", "The language model is not answering.", recovery="Try again in a minute.") from e
            raise AssertionError("unreachable")
        finally:
            ms = int((time.monotonic() - t0) * 1000)
            tin, tout = (reply.tokens_in, reply.tokens_out) if reply else (0, 0)
            await self.scheduler.settle(grant, tin + tout if reply else 0, reply.headers if reply else None)
            log.info("llm %s: model %s, %d in, %d out, %d ms, %s", purpose, body["model"], tin, tout, ms, status)
            await self.recorder({"answer_id": answer_id, "purpose": purpose, "model": body["model"], "tokens_in": tin, "tokens_out": tout, "latency_ms": ms, "status": status})

    async def structured(
        self,
        purpose: str,
        system: str,
        user: str,
        schema: type[T],
        *,
        mode: str = "base",
        answer_id: str | None = None,
        effort: str | None = None,
        max_out: int | None = None,
        model: str | None = None,
    ) -> T:
        body, est = self._body(purpose, system, user, model, effort, max_out)
        body["response_format"] = {"type": "json_schema", "json_schema": {"name": schema.__name__, "strict": True, "schema": strict_schema(schema)}}
        reply = await self._send(body, est, purpose, mode, answer_id)
        try:
            return schema.model_validate(json.loads(reply.content))
        except (ValueError, ValidationError) as e:
            raise EngineError("plan_invalid", "The language model's reply could not be understood.", recovery="Rephrase the question, or ask again.") from e

    async def stream_text(
        self,
        purpose: str,
        system: str,
        user: str,
        *,
        mode: str = "base",
        answer_id: str | None = None,
        max_out: int | None = None,
        model: str | None = None,
    ) -> AsyncIterator[str]:
        """Text deltas for narration (p. 52 §17.3). No schema: strict mode cannot stream."""
        body, est = self._body(purpose, system, user, model, None, max_out)
        grant = await self.scheduler.acquire(body["model"], est, mode)
        t0 = time.monotonic()
        tin = tout = 0
        status = "ok"
        started = False
        try:
            for attempt in range(2):
                try:
                    async for part in self.transport.stream(body):
                        if isinstance(part, Reply):
                            tin, tout = part.tokens_in, part.tokens_out
                        else:
                            started = True
                            yield part
                    break
                except RateLimited as e:
                    if attempt == 0 and not started and e.retry_after <= MAX_RATE_LIMIT_WAIT_S:  # nothing was sent on, so it can start over
                        log.info("llm %s: 429, waiting %.1f s", purpose, e.retry_after)
                        await self.sleep(e.retry_after)
                        continue
                    status = "rate_limited"
                    raise busy(e.retry_after) from e
        finally:
            await self.scheduler.settle(grant, tin + tout)
            await self.recorder({"answer_id": answer_id, "purpose": purpose, "model": body["model"], "tokens_in": tin, "tokens_out": tout, "latency_ms": int((time.monotonic() - t0) * 1000), "status": status})


_gateway: Gateway | None = None
_scheduler: TokenScheduler | None = None


def scheduler() -> TokenScheduler:
    global _scheduler
    if _scheduler is None:
        s = settings()
        store = MemoryStore()
        if s.queue == "redis":
            from redis.asyncio import Redis

            store = RedisStore(Redis.from_url(s.redis_url))
        _scheduler = TokenScheduler(s.llm_tpm, s.llm_tpd, s.llm_rpm, s.llm_rpd, store=store)
    return _scheduler


def gateway() -> Gateway:
    """GPT-OSS-120B on Groq by default; switches to OpenAI when toggled on."""
    global _gateway
    if _gateway is None:
        s = settings()
        key = s.active_llm_api_key
        if not key:
            prov = "OpenAI" if s.is_openai else "Groq"
            var = "OPENAI_API_KEY" if s.is_openai else "GROQ_API_KEY"
            raise EngineError("model_unavailable", f"The {prov} API key is not configured.", recovery=f"Set {var} in .env.")
        base_url = OPENAI_BASE if s.is_openai else GROQ_BASE
        _gateway = Gateway(GroqTransport(key, base_url=base_url), scheduler(), s.active_llm_model)
    return _gateway


def set_gateway(g: Gateway | None) -> None:
    global _gateway
    _gateway = g
