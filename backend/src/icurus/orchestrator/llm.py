"""The language model, behind one replaceable interface (ICU-VIS-001 §12, D-10).

GPT-OSS-120B through Groq by default. Only text goes in: the question, the Project context as
text, and Result values (R-20). Never imagery, files, keys, emails or others' private Threads.
"""

from __future__ import annotations

import json
import logging
import time
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from icurus.core.config import settings
from icurus.engine.errors import EngineError
from icurus.llm.scripted import LLM, ScriptedLLM  # noqa: F401 - moved; re-exported for the land orchestrator

log = logging.getLogger("icurus.llm")
T = TypeVar("T", bound=BaseModel)


class GroqLLM:
    def __init__(self, api_key: str | None = None, model: str | None = None):
        from openai import OpenAI

        s = settings()
        key = api_key or s.active_llm_api_key
        if not key:
            prov = "OpenAI" if s.is_openai else "Groq"
            var = "OPENAI_API_KEY" if s.is_openai else "GROQ_API_KEY"
            raise EngineError("model_unavailable", f"The {prov} API key is not configured on this server.", recovery=f"Ask the administrator to set {var}.")
        self.model = model or s.active_llm_model
        base_url = "https://api.openai.com/v1" if s.is_openai else "https://api.groq.com/openai/v1"
        self.client = OpenAI(api_key=key, base_url=base_url, timeout=30, max_retries=0)

    def structured(self, system: str, user: str, schema: type[T], purpose: str) -> T:
        """JSON mode plus schema validation, with one repair attempt; provider busy is reported
        with a retry time (WS-15.c)."""
        from openai import APIConnectionError, APIStatusError, RateLimitError

        instructions = f"{system}\n\nReply with one JSON object that matches this JSON Schema exactly:\n{json.dumps(schema.model_json_schema())}"
        messages = [{"role": "system", "content": instructions}, {"role": "user", "content": user}]
        last_err = None
        for attempt in range(3):
            t0 = time.time()
            try:
                r = self.client.chat.completions.create(model=self.model, messages=messages, response_format={"type": "json_object"}, temperature=0, max_tokens=2000)
            except RateLimitError as e:
                retry = int(float(e.response.headers.get("retry-after", "8"))) if e.response is not None else 8
                if attempt < 2 and retry <= 10:
                    time.sleep(retry)
                    continue
                raise EngineError("provider_busy", "The language model is busy.", retry_after=retry) from e
            except (APIConnectionError, APIStatusError) as e:
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise EngineError("model_unavailable", "The language model is not answering.", recovery="Try again in a minute.") from e
            content = r.choices[0].message.content or "{}"
            log.info("llm %s: %.2fs, %s tokens", purpose, time.time() - t0, getattr(r.usage, "total_tokens", "?"))
            try:
                return schema.model_validate(json.loads(content))
            except (ValueError, ValidationError) as e:
                last_err = e
                messages += [{"role": "assistant", "content": content}, {"role": "user", "content": f"That JSON does not match the schema: {str(e)[:600]}. Reply again with corrected JSON only."}]
        raise EngineError("plan_invalid", "The language model's reply could not be understood.", recovery="Rephrase the question, or ask again.") from last_err


_llm: LLM | None = None


def llm() -> LLM:
    global _llm
    if _llm is None:
        _llm = GroqLLM()
    return _llm


def set_llm(x: LLM | None) -> None:
    global _llm
    _llm = x
