"""WP-03: the LLM gateway with strict schemas, effort per purpose, streaming, the token scheduler
and llm_calls (spec p. 15 to 17, p. 34 §9.6, p. 54 Table 32). No network: a recorded transport."""

import asyncio

import pytest
from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import select

from icurus.capabilities.choice import choice_set_for
from icurus.db.models import LlmCall
from icurus.db.session import maker
from icurus.engine.errors import EngineError
from icurus.llm.gateway import Gateway
from icurus.llm.scheduler import MemoryStore, RedisStore, TokenScheduler
from icurus.llm.scripted import RecordedTransport
from icurus.llm.strict import StrictSchemaError, strict_schema
from icurus.understand.schema import ResearchIntent

INTENT = {
    "question": "How strong was the storm on 10 May 2024?",
    "language": "en",
    "kind": "analytical",
    "targets": [{"text": "Earth", "frame": "global", "role": "subject"}],
    "time": {"text": "10 May 2024", "start": "2024-05-10T00:00Z", "end": "2024-05-11T00:00Z", "relative": "historical"},
    "asks": [{"operation": "measure", "measurand": "kp", "object": "geomagnetic_storm", "sub_question": None}],
    "comparison": {"type": "historical_rank", "against": "since 2003"},
    "audience": "general",
    "output_hints": ["chart"],
    "assumptions": ["Time window is the UTC day"],
    "clarify": None,
}


class FakeTime:
    def __init__(self) -> None:
        self.t = 1000.0
        self.slept: list[float] = []

    def clock(self) -> float:
        return self.t

    async def sleep(self, s: float) -> None:
        self.slept.append(s)
        self.t += s
        await asyncio.sleep(0)


def make(replies, tpm=8000, tpd=200000, rpm=30, rpd=1000, calls=None):
    ft = FakeTime()
    sch = TokenScheduler(tpm, tpd, rpm, rpd, clock=ft.clock, sleep=ft.sleep, today=lambda: "2026-10-31")
    rows = calls if calls is not None else []

    async def rec(row):
        rows.append(row)

    tr = RecordedTransport(replies)
    return Gateway(tr, sch, "openai/gpt-oss-120b", recorder=rec, sleep=ft.sleep), tr, sch, ft, rows


# ---- strict schemas ----


def _walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


@pytest.mark.parametrize("model", [ResearchIntent, choice_set_for(["c1", "c2", "c3"])])
def test_strict_schema_export(model):
    s = strict_schema(model)
    for node in _walk(s):
        if node.get("type") == "object":
            assert node["additionalProperties"] is False
            assert set(node["required"]) == set(node["properties"])
        assert "default" not in node and "title" not in node


def test_intent_schema_shape():
    s = strict_schema(ResearchIntent)
    assert {"question", "language", "comparison"} <= set(s["required"])  # G-1, G-2
    comp = s["properties"]["comparison"]["anyOf"]
    assert {"$ref": "#/$defs/Comparison"} in comp and {"type": "null"} in comp
    assert s["$defs"]["Target"]["properties"]["frame"]["enum"] == ["earth_geographic", "sky_icrs", "heliographic", "selenographic", "station", "global"]


def test_choice_enum_is_built_from_the_shortlist():
    s = strict_schema(choice_set_for(["c1", "c4"]))
    assert s["$defs"]["Choice"]["properties"]["chain_id"]["enum"] == ["c1", "c4"]
    with pytest.raises(ValidationError):
        choice_set_for(["c1"]).model_validate({"choices": [{"ask_index": 0, "chain_id": "c9", "reason": "x"}], "extra_context": [], "decline": None})


def test_strict_schema_fails_loudly():
    class WithDefault(BaseModel):
        model_config = ConfigDict(extra="forbid")
        a: int = 3

    class Loose(BaseModel):
        a: int

    class Bounded(BaseModel):
        model_config = ConfigDict(extra="forbid")
        a: list[int]
        b: str

    with pytest.raises(StrictSchemaError, match="required"):
        strict_schema(WithDefault)
    with pytest.raises(StrictSchemaError, match="additionalProperties"):
        strict_schema(Loose)
    strict_schema(Bounded)


# ---- gateway ----


async def test_structured_call_body_effort_and_budget():
    gw, tr, _, _, rows = make({"ResearchIntent": [{"content": INTENT, "tokens_in": 1500, "tokens_out": 380}]})
    intent = await gw.structured("understand", "SYSTEM", "QUESTION", ResearchIntent, answer_id="an1")
    assert intent.asks[0].measurand == "kp"
    body = tr.bodies[0]
    assert body["model"] == "openai/gpt-oss-120b"
    assert body["reasoning_effort"] == "low" and body["max_completion_tokens"] == 600
    rf = body["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["strict"] is True and rf["json_schema"]["name"] == "ResearchIntent"
    assert "stream" not in body and "tools" not in body
    assert rows == [{"answer_id": "an1", "purpose": "understand", "model": "openai/gpt-oss-120b", "tokens_in": 1500, "tokens_out": 380, "latency_ms": rows[0]["latency_ms"], "status": "ok"}]


async def test_efforts_follow_table_32():
    sets = choice_set_for(["c1"])
    reply = {"content": {"choices": [{"ask_index": 0, "chain_id": "c1", "reason": "fits"}], "extra_context": [], "decline": None}}
    gw, tr, *_ = make({"ChoiceSet": [reply]})
    await gw.structured("choose", "S", "U", sets)
    assert (tr.bodies[0]["reasoning_effort"], tr.bodies[0]["max_completion_tokens"]) == ("medium", 400)
    with pytest.raises(ValueError):
        await gw.structured("summarise", "S", "U", sets)


async def test_429_waits_retry_after_and_retries_once():
    gw, _, _, ft, rows = make({"ResearchIntent": [{"rate_limited": 3}, {"content": INTENT, "tokens_in": 10, "tokens_out": 10}]})
    await gw.structured("understand", "S", "U", ResearchIntent)
    assert 3.0 in ft.slept
    assert rows[-1]["status"] == "ok"

    gw, _, _, _, rows = make({"ResearchIntent": [{"rate_limited": 2}, {"rate_limited": 2}, {"content": INTENT}]})
    with pytest.raises(EngineError) as e:
        await gw.structured("understand", "S", "U", ResearchIntent)
    assert e.value.code == "provider_busy" and e.value.retry_after == 2
    assert rows[-1]["status"] == "rate_limited"

    # a limit of minutes fails at once with when to come back, instead of hanging the answer
    gw, _, _, ft, rows = make({"ResearchIntent": [{"rate_limited": 492}, {"content": INTENT}]})
    with pytest.raises(EngineError) as e:
        await gw.structured("understand", "S", "U", ResearchIntent)
    assert e.value.code == "provider_busy" and "8 minutes" in e.value.message and 492.0 not in ft.slept


async def test_stream_text_yields_deltas():
    gw, tr, *_ , rows = make({"text": [{"parts": ["The storm ", "reached ", "{f_01}."], "tokens_in": 900, "tokens_out": 12}]})
    out = [d async for d in gw.stream_text("narrate", "S", "U", mode="base")]
    assert "".join(out) == "The storm reached {f_01}."
    assert "response_format" not in tr.bodies[0]
    assert rows[-1]["tokens_out"] == 12


# ---- scheduler ----


async def test_scheduler_serves_base_before_a_queued_deep_call():
    now = [0.0]

    async def tick(_s):
        await asyncio.sleep(0)  # the clock only moves when the test moves it

    sch = TokenScheduler(6000, 200000, 30, 1000, clock=lambda: now[0], sleep=tick, today=lambda: "d")
    await sch.acquire("m", 6000, "base")  # the minute's tokens are used up
    order = []

    async def ask(mode):
        await sch.acquire("m", 3000, mode)
        order.append(mode)

    # Deep asks first, then Mild, then Base, all while the bucket is empty
    tasks = [asyncio.create_task(ask(m)) for m in ("deep", "mild", "base")]
    for _ in range(5):
        await asyncio.sleep(0)
    assert order == [] and sch._queue and len(sch._queue) == 3
    for _ in range(3):  # 30 s refill 3000 tokens: one call at a time
        now[0] += 30
        for _ in range(10):
            await asyncio.sleep(0)
    await asyncio.gather(*tasks)
    assert order == ["base", "mild", "deep"]


async def test_deep_is_refused_near_the_daily_budget_and_base_continues():
    sch = TokenScheduler(8000, 10000, 30, 1000, today=lambda: "d")
    await sch.store.add_day("d", 9100, 1, "base")
    with pytest.raises(EngineError) as e:
        await sch.acquire("m", 500, "deep")
    assert e.value.code == "deep_unavailable"
    await sch.acquire("m", 500, "base")
    with pytest.raises(EngineError):
        await sch.acquire("m", 2000, "base")  # past the day


async def test_headers_correct_the_bucket():
    sch = TokenScheduler(8000, 200000, 30, 1000, today=lambda: "d")
    g = await sch.acquire("m", 1000, "base")
    await sch.settle(g, 900, {"x-ratelimit-remaining-tokens": "1200", "x-ratelimit-remaining-requests": "4"})
    snap = await sch.snapshot("m")
    assert snap["minute"]["tokens_available"] <= 1201 and snap["minute"]["requests_available"] <= 5
    assert snap["day"]["tokens_used"] == 900 and snap["day"]["by_mode"] == {"base": 900}


class FakeRedis:
    def __init__(self):
        self.h: dict[str, dict[str, str]] = {}

    async def hgetall(self, k):
        return {a.encode(): str(b).encode() for a, b in self.h.get(k, {}).items()}

    async def hset(self, k, mapping):
        self.h.setdefault(k, {}).update({a: str(b) for a, b in mapping.items()})

    async def hincrby(self, k, f, n):
        d = self.h.setdefault(k, {})
        d[f] = str(int(d.get(f, "0")) + n)

    async def expire(self, k, s):
        pass


async def test_redis_store_shares_state():
    r = FakeRedis()
    a = TokenScheduler(8000, 200000, 30, 1000, store=RedisStore(r), today=lambda: "d")
    b = TokenScheduler(8000, 200000, 30, 1000, store=RedisStore(r), today=lambda: "d")
    g = await a.acquire("m", 5000, "mild")
    await a.settle(g, 5000)
    assert set(r.h) == {"llm:bucket:m", "llm:day:d"}
    snap = await b.snapshot("m")
    assert snap["day"]["tokens_used"] == 5000 and snap["day"]["by_mode"] == {"mild": 5000}
    assert snap["minute"]["tokens_available"] < 4000
    assert isinstance(MemoryStore(), MemoryStore)


async def test_llm_calls_rows_are_written(client):
    from icurus.llm.gateway import record_call

    ft = FakeTime()
    sch = TokenScheduler(8000, 200000, 30, 1000, clock=ft.clock, sleep=ft.sleep, today=lambda: "d")
    gw = Gateway(RecordedTransport({"ResearchIntent": [{"content": INTENT, "tokens_in": 1234, "tokens_out": 321}]}), sch, "openai/gpt-oss-120b", recorder=record_call)
    await gw.structured("understand", "S", "U", ResearchIntent)
    async with maker()() as db:
        row = await db.scalar(select(LlmCall).where(LlmCall.tokens_in == 1234))
    assert row is not None and row.purpose == "understand" and row.tokens_out == 321 and row.status == "ok"


async def test_a_stream_waits_once_when_rate_limited():
    from icurus.llm.gateway import RateLimited, Reply

    class Busy:
        def __init__(self, failures):
            self.failures = failures

        async def stream(self, body):
            if self.failures:
                self.failures -= 1
                raise RateLimited(0.5)
            yield "ok"
            yield Reply("", 1, 1, {})

    async def rec(_):
        pass

    waits = []

    async def sleep(s):
        waits.append(s)

    def make(failures):
        return Gateway(Busy(failures), TokenScheduler(8000, 200000, 30, 1000), "m", recorder=rec, sleep=sleep)

    assert [d async for d in make(1).stream_text("narrate", "S", "U")] == ["ok"] and waits == [0.5]
    with pytest.raises(EngineError) as e:
        [d async for d in make(2).stream_text("narrate", "S", "U")]
    assert e.value.code == "provider_busy"
