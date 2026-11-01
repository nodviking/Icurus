"""WP-16: the answer document, streamed narration with a locked fact sheet, and numeric and
comparative verification (ICU-BE-003 §17). The model is a stand-in that writes its stream from the
fact sheet it is given, so the placeholders are real finding ids."""

import json
import re
from pathlib import Path

import pytest
from sqlalchemy import select as sql_select

from icurus.answers.document import AnswerDocument
from icurus.answers.narrate import narrate_document
from icurus.answers.verify import allowed_numbers, check_sentence, split_headline, split_sentences, substitute, take_units
from icurus.conversation.modes import mode as get_mode
from icurus.conversation.service import AskRequest, answer
from icurus.db.models import Visual
from icurus.db.session import maker
from icurus.engine.errors import EngineError
from icurus.findings.lint import lint_document
from icurus.findings.model import FactSheet
from icurus.llm.gateway import Gateway
from icurus.llm.prompts import SECTIONS
from icurus.llm.scheduler import TokenScheduler
from icurus.llm.scripted import RecordedTransport
from tests.test_modes import EX, deps, thread_for

PH = re.compile(r"\{(f_[a-z0-9_]+)\} ([^:]+):")


class Narrator:
    """Understand from recorded replies; narration written from the prompt's fact sheet.
    `template` uses {kp} and {scale} for the placeholders of those findings."""

    def __init__(self, intents, template: str, rewrite: str = ""):
        async def rec(_):
            pass

        self.g = Gateway(RecordedTransport({"ResearchIntent": [{"content": i} for i in intents]}), TokenScheduler(8000, 200000, 30, 1000), "openai/gpt-oss-120b", recorder=rec)
        self.template, self.rewrite = template, rewrite
        self.model = "openai/gpt-oss-120b"
        self.systems: list[str] = []

    async def structured(self, *a, **kw):
        return await self.g.structured(*a, **kw)

    async def stream_text(self, purpose, system, user, **kw):
        self.systems.append(system)
        if user.startswith("Sentence:"):
            text = self.rewrite.format(**self._ids(system)) if self.rewrite else ""
        else:
            text = self.template.format(**self._ids(system))
        for i in range(0, len(text), 7):  # arrives in small pieces
            yield text[i : i + 7]

    @staticmethod
    def _ids(system: str) -> dict:
        found = {title.strip(): fid for fid, title in PH.findall(system)}
        return {"kp": "{" + found.get("Peak value of kp", "f_none") + "}", "scale": "{" + found.get("NOAA scale", "f_none") + "}"}


STORM = "The storm of 10 May 2024 reached {scale} on the NOAA scale. Kp peaked at {kp}. It was 42 times stronger than usual. Aurora was seen far south."


async def _storm(client, template, rewrite=""):
    uid, pid, tid = await thread_for(client)
    events = []
    from icurus.execution import events as ev_mod

    real = ev_mod.broker.publish
    ev_mod.broker.publish = lambda p, e: (events.append(e), real(p, e))
    try:
        n = Narrator([EX["3_storm"]], template, rewrite)
        d, _ = deps(n)
        res = await answer(AskRequest(pid, tid, uid, EX["3_storm"]["question"]), d)
    finally:
        ev_mod.broker.publish = real
    return res, [e for e in events if e.get("answer_id") == res.answer_id], n


async def test_narrated_base_answer(client, world):
    res, events, n = await _storm(client, STORM)
    doc = AnswerDocument.model_validate(res.document)
    assert res.status == "complete"
    assert doc.headline == "The storm of 10 May 2024 reached G5 on the NOAA scale."
    para = next(b for b in doc.blocks if b.type == "paragraph")
    assert "{f_" in para.text and para.refs  # stored with placeholders
    assert [b.type for b in doc.blocks][:3] == ["kpi_row", "paragraph", "visual"]
    # the invented number never reached the user, in the stream or in the document
    deltas = "".join(e["text"] for e in events if e["type"] == "answer_delta")
    assert "42 times" not in deltas and "42 times" not in json.dumps(res.document)
    assert "Kp peaked at 9.00." in deltas
    assert lint_document(res.document, res.findings) == []
    assert "Use only the facts below" in n.systems[0] and "[Measured]" in n.systems[0]


async def test_a_failed_sentence_is_rewritten_once(client, world):
    _, events, _ = await _storm(client, STORM, rewrite="Kp reached {kp} at its peak.")
    deltas = "".join(e["text"] for e in events if e["type"] == "answer_delta")
    assert "Kp reached 9.00 at its peak." in deltas and "42 times" not in deltas


async def test_unsupported_comparatives_are_dropped(client, world):
    _, events, _ = await _storm(client, "Kp peaked at {kp}. Kp was higher than in 2003, reaching {kp}.")
    deltas = "".join(e["text"] for e in events if e["type"] == "answer_delta")
    assert "higher" not in deltas


async def test_visuals_are_stored_and_announced(client, world):
    res, events, _ = await _storm(client, STORM)
    vids = [b["visual"] for b in res.document["blocks"] if b["type"] == "visual"]
    assert vids and [e["visual_id"] for e in events if e["type"] == "visual_ready"] == vids
    async with maker()() as db:
        rows = (await db.scalars(sql_select(Visual).where(Visual.answer_id == res.answer_id))).all()
    assert {r.id for r in rows} == set(vids) and all(r.spec["accessibility"]["summary"] for r in rows)


async def test_narration_falls_back_to_the_deterministic_composer(client, world):
    res, _, _ = await _storm(client, "{{nothing}} 3.14159 is a number.")
    assert res.status == "complete" and res.document["headline"].startswith(("NOAA scale", "Peak value", "Latest value"))


async def test_explanations_are_labelled_and_carry_no_numbers(client, world):
    uid, pid, tid = await thread_for(client)
    n = Narrator([EX["explain_aurora"]], "Auroras happen when charged particles from the Sun reach the upper atmosphere. They glow at 557 nanometres. The magnetic field guides them to the poles.")
    d, _ = deps(n)
    res = await answer(AskRequest(pid, tid, uid, "What causes auroras?"), d)
    doc = res.document
    assert doc["label"] == "Explanation" and doc["trust"] is None
    assert doc["headline"].startswith("Auroras happen")
    assert "557" not in json.dumps(doc)  # a number about the world without a finding
    assert not any(b["type"] in ("kpi_row", "method_note") for b in doc["blocks"])


def test_verification_rules():
    from icurus.findings.model import Display, Finding, Provenance, Value

    f = Finding(id="f_aaaa", kind="quantity", title="Trend", value=Value(magnitude=0.24, unit="degC/decade"), display=Display(value="0.240°C per decade", sentence="0.240°C per decade"), provenance=Provenance(tag="derived", capability="algo.sen_slope"))
    fs = {f.id: f}
    ok = allowed_numbers([f], ["Is Delhi getting hotter since 1980?"])
    assert check_sentence("Delhi warmed by {f_aaaa} since 1980.", fs, ok).ok
    assert not check_sentence("Delhi warmed by 0.3°C per decade.", fs, ok).ok
    assert not check_sentence("It rose by {f_zzzz}.", fs, ok).ok
    assert check_sentence("Temperatures have been increasing by {f_aaaa}.", fs, ok).ok  # a trend finding compares
    assert substitute("Warming of {f_aaaa}.", fs) == "Warming of 0.240°C per decade."
    assert split_sentences("One. Two? Three!") == ["One.", "Two?", "Three!"]


async def test_follow_ups_come_from_unused_chains(client, world):
    res, _, _ = await _storm(client, STORM)
    ups = next((b["items"] for b in res.document["blocks"] if b["type"] == "follow_ups"), [])
    assert ups and all(isinstance(x, str) and x for x in ups)


class Scripted:
    """Stands in for the budgeted gateway: replies by section, and counts its calls."""

    def __init__(self, replies: dict[str, str], max_calls: int = 20, fail_on: str | None = None):
        self.replies, self.max_calls, self.fail_on = replies, max_calls, fail_on
        self.calls: list[tuple[str, str, int | None]] = []

    def calls_left(self) -> int:
        return self.max_calls - len(self.calls)

    async def stream_text(self, purpose, system, user, **kw):
        section = "rewrite" if user.startswith("Sentence:") else user.split("Section: ")[1].split("\n")[0]
        if section == self.fail_on:
            raise EngineError("provider_busy", "busy")
        self.calls.append((section, system, kw.get("max_out")))
        yield self.replies.get(section, f"Text of {section}.")


def _finding():
    from icurus.findings.model import Display, Finding, Provenance, Value

    return Finding(id="f_aaaa", kind="quantity", title="Trend", value=Value(magnitude=0.24, unit="degC/decade"), display=Display(value="0.24°C per decade", range="0.1 to 0.3", sentence="0.24°C per decade"), provenance=Provenance(tag="derived", capability="algo.sen_slope"))


def _intent(kind="analytical"):
    from icurus.understand.schema import ResearchIntent

    return ResearchIntent.model_validate({**EX["3_storm"], "kind": kind})


async def _narrate(gw, mode_name="base", kind="analytical", context=()):
    return await narrate_document(intent=_intent(kind), mode=get_mode(mode_name), sheet=FactSheet(findings=[_finding()]), context=list(context), method="Used data.", sources=[], events=None, gateway=gw, upgrade=None, selection=None)


def test_units_keep_the_layout():
    text = "Answer first. Then more.\n\n- **One** {f_a}\n1. Two. Three\n| a. B | c |\n"
    assert take_units(text, final=True)[0] == [("Answer first.", " "), ("Then more.", "\n\n"), ("- **One** {f_a}", "\n"), ("1. Two.", " "), ("Three", "\n"), ("| a. B | c |", "\n")]
    assert take_units("One. Two")[0] == [("One.", " ")]
    assert take_units("One\n") == ([], "One\n")  # another line break may still arrive
    assert split_headline("**Warming** of {f_a}.\n\n- A\n- B") == ("Warming of {f_a}.", "- A\n- B")


def test_markup_is_not_a_number():
    ok = allowed_numbers([_finding()], [])
    assert check_sentence("1. Warming of {f_aaaa}.", {"f_aaaa": _finding()}, ok).ok
    assert not check_sentence("1. Warming of 7 degrees.", {"f_aaaa": _finding()}, ok).ok


@pytest.mark.parametrize(("name", "sections"), [("base", ["answer"]), ("mild", ["answer", "how_we_know"]), ("deep", ["summary", "key_findings", "method", "detailed_results", "uncertainty"])])
async def test_each_mode_has_its_own_depth(name, sections):
    gw = Scripted({})
    doc = await _narrate(gw, name)
    assert [c[0] for c in gw.calls] == sections
    assert [b["text"] for b in doc["blocks"] if b["type"] == "heading"] == [s.heading for s in SECTIONS[name] if s.name in sections and s.heading]
    assert all(c[2] == next(s.max_out for s in SECTIONS[name] if s.name == c[0]) for c in gw.calls)
    assert "range 0.1 to 0.3" in gw.calls[0][1]


async def test_the_narrated_layout_reaches_the_document():
    doc = await _narrate(Scripted({"answer": "Warming of {f_aaaa}.\n\nIt matters.\n\n- One\n- Two"}))
    assert doc["headline"] == "Warming of 0.24°C per decade."
    assert next(b for b in doc["blocks"] if b["type"] == "paragraph")["text"] == "It matters.\n\n- One\n- Two"


async def test_a_rewrite_never_takes_a_later_sections_call():
    gw = Scripted({"answer": "Warming of {f_aaaa}. It was 42 times more."}, max_calls=2)
    doc = await _narrate(gw, "mild")
    assert [c[0] for c in gw.calls] == ["answer", "how_we_know"]
    assert "42" not in json.dumps(doc)


async def test_a_later_failure_keeps_what_was_written():
    doc = await _narrate(Scripted({}, fail_on="method"), "deep")
    assert [b["text"] for b in doc["blocks"] if b["type"] == "heading"] == ["Summary", "Key findings"]
    assert "some sections are missing" in json.dumps(doc)


async def test_explanations_deepen_with_the_mode():
    gw = Scripted({"answer": "Warmer air holds more water. It rains at 557 nanometres."})
    doc = await _narrate(gw, "mild", "explanatory")
    assert [c[0] for c in gw.calls] == ["answer", "how_it_works", "why_it_matters"]
    assert doc["headline"] == "Warmer air holds more water."  # a comparison needs no finding here
    assert "557" not in json.dumps(doc) and "Use only the facts" not in gw.calls[0][1]


pytest.importorskip("matplotlib")
_ = Path
