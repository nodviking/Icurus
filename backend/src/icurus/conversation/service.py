"""The conversation service (spec p. 33 to 34 §9, p. 52 to 53 §17): one question becomes one answer.

quota -> understand -> resolve targets (or clarify) -> select -> plan -> run within the mode's
wall clock -> findings -> answer document -> Thread message and state. Base runs the top chain
and asks before a specialist model slower than 45 s; Mild adds a context chain; Deep stops at the
Plan sheet. Budgets (calls, tokens, chains, model calls, wall clock) are enforced and written to
the answer's trace. Every stage publishes its Table 18 event.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select as sql_select

from icurus.answers.narrate import follow_ups, narrate_document
from icurus.capabilities.registry import Registry
from icurus.capabilities.registry import registry as default_registry
from icurus.capabilities.select import Context, Selection, select, store_trace
from icurus.conversation import quota
from icurus.conversation.compose import compose
from icurus.conversation.modes import Mode
from icurus.conversation.modes import mode as get_mode
from icurus.core.errors import ApiError
from icurus.db.models import Answer, Dataset, Message, Project, Region, Thread
from icurus.db.models import Finding as FindingRow
from icurus.db.models import Intent as IntentRow
from icurus.db.models import TaskGraph as TaskGraphRow
from icurus.db.models import Visual as VisualRow
from icurus.db.session import maker
from icurus.engine.errors import EngineError
from icurus.execution.answer import execute_answer
from icurus.execution.events import AnswerEvents
from icurus.execution.executor import Executor
from icurus.execution.record import recorder, save_graph
from icurus.execution.runners import Runners
from icurus.findings.model import FactSheet, Finding
from icurus.findings.pipeline import TaskOutput, derive_data, process
from icurus.findings.validity import cross_source, grade, honesty_notes, validate
from icurus.llm.budget import BudgetedGateway
from icurus.understand import resolve as R
from icurus.understand.context import remember
from icurus.understand.extract import understand
from icurus.understand.schema import ResearchIntent
from icurus.understand.timeparse import Interval, parse
from icurus.viz.compose import compose_visuals
from icurus.viz.geo import answer_geo

log = logging.getLogger("icurus.conversation")
SCOPE = "land and vegetation, solid Earth, the Sun and space weather, planetary science, astronomy, oceans, atmosphere and weather, and climate"
UPGRADE = "For the full picture, run this as Mild or Deep Research."
# beyond the mode's wall clock for the run itself: understanding, choosing and writing the answer
OVERALL_MARGIN_S = 300
INTERNAL_FAILURE = "ICURUS could not finish this answer because of a problem on our side. Nothing was invented to fill the gap. You can try again."


@dataclass
class AskRequest:
    project_id: str
    thread_id: str
    user_id: str
    question: str
    mode: str = "base"
    message_id: str | None = None
    tz: str = "UTC"
    confirmed: bool = False  # the user said yes to a slow specialist model, or pressed Run on the Plan sheet
    answer_id: str | None = None  # an answer row the API already created (POST .../messages, rerun, run)
    targets: list[dict] = field(default_factory=list)  # from the target chip: resolved targets, or {frame, text}
    overrides: dict = field(default_factory=dict)  # {"choice": {ask index: chain signature}} from PATCH /plans
    parent_id: str | None = None
    reply_message_id: str | None = None  # the Thread message that shows this run and receives its outcome


# answers running in this process, for Cancel (POST /answers/{aid}/cancel)
RUNNING: dict[str, asyncio.Event] = {}


def request_json(req: AskRequest) -> dict:
    return {"question": req.question, "mode": req.mode, "tz": req.tz, "targets": req.targets, "overrides": req.overrides, "message_id": req.message_id, "reply_message_id": req.reply_message_id}


@dataclass
class Deps:
    gateway: Any  # Gateway or a stand-in with .structured and .stream_text
    registry: Registry = field(default_factory=default_registry)
    runners: Callable[..., Awaitable[dict]] | None = None
    places: Callable[[str], Awaitable[list[dict]]] | None = None
    health: dict[str, str] = field(default_factory=dict)
    now: Callable[[], datetime] = lambda: datetime.now(UTC)
    narrate: Callable[..., Awaitable[dict]] | None = None  # WP-16; None: the deterministic composer
    post_message: Callable[..., Awaitable[Any]] | None = None


@dataclass
class Result:
    answer_id: str
    status: str
    document: dict[str, Any]
    findings: list[Finding] = field(default_factory=list)
    selection: Selection | None = None
    budget: dict[str, Any] = field(default_factory=dict)


def _target_dict(r: R.Resolved) -> dict[str, Any]:
    return {k: v for k, v in {"name": r.name, "frame": r.frame, "geometry": r.geometry, "coordinates": r.coordinates, "region_id": r.region_id}.items() if v is not None}


def _area(geom: dict | None) -> float | None:
    if not geom:
        return None
    try:
        from icurus.engine.geo import geodesic_area_km2

        return geodesic_area_km2(geom)
    except Exception:  # noqa: BLE001 - area is only used for the max-area filter
        return None


async def _post(deps: Deps, req: AskRequest, kind: str, text: str, data: dict) -> None:
    if deps.post_message is not None:
        await deps.post_message(req, kind, text, data)
        return
    from icurus.orchestrator.service import add_message, publish

    async with maker()() as db:
        t = await db.get(Thread, req.thread_id)
        reply = await db.get(Message, req.reply_message_id) if req.reply_message_id else None
        if reply is None:
            await add_message(db, t, "assistant", kind, text, data)
            return
        reply.kind, reply.text, reply.data = kind, text, data
        t.updated_at = deps.now()
        await db.commit()
        await publish(db, t, reply)


async def _set(answer_id: str, **values: Any) -> None:
    async with maker()() as db:
        a = await db.get(Answer, answer_id)
        for k, v in values.items():
            setattr(a, k, v)
        await db.commit()


def _method(sel: Selection, outputs: list[dict], iv: Interval | None, registry: Registry) -> str:
    names = []
    for c in sel.choice.values():
        for cap in c.caps:
            if cap.kind == "data" and cap.title not in names:
                names.append(cap.title)
    when = f" for {iv.text}" if iv and iv.text else ""
    return f"Used {', '.join(names)}{when}." if names else "No data source was used."


def _sources(outputs: list[dict]) -> list[dict[str, str]]:
    seen, out = set(), []
    for o in outputs:
        if "source" in o and o["source"] not in seen:
            seen.add(o["source"])
            out.append({"name": o.get("attribution", o["source"]), "id": o["source"], "licence": o.get("licence", "")})
    return out


async def project_context(db, project_id: str) -> tuple[str | None, list[dict]]:
    """What the question is asked within: the Project's description and uploaded data, and its
    saved places. The server reads these from the Project the Thread belongs to; an independent
    chat has only the owner's own places and no Project description."""
    p = await db.get(Project, project_id)
    regions = [{"id": r.id, "name": r.name, "geometry": r.geometry} for r in (await db.scalars(sql_select(Region).where(Region.project_id == project_id, Region.deleted_at.is_(None)))).all()]
    if p is None or p.personal:
        return None, regions
    names = (await db.scalars(sql_select(Dataset.name).where(Dataset.project_id == project_id, Dataset.deleted_at.is_(None)).limit(20))).all()
    bits = [p.name, p.description.strip()[:400], f"theme {p.theme}" if p.theme else "", f"subdomain {p.subdomain}" if p.subdomain else "", f"uploaded data: {', '.join(names)}" if names else ""]
    return "; ".join(b for b in bits if b), regions


async def answer(req: AskRequest, deps: Deps) -> Result:
    """One question becomes one answer, and the answer always ends: whatever goes wrong, it is
    recorded as failed with the cause, and the reader sees that and can try again."""
    limit = get_mode(req.mode).wall_hard_s + OVERALL_MARGIN_S
    try:
        async with asyncio.timeout(limit):
            return await _answer(req, deps)
    except ApiError:
        raise  # refused before it started (the quota): the request itself reports this
    except TimeoutError:
        if req.answer_id is None:
            raise
        if req.answer_id in RUNNING:
            RUNNING[req.answer_id].set()
        return await _abort(req, deps, f"This answer did not finish within {round(limit / 60)} minutes and was stopped. You can try again.", {"code": "timeout", "limit_s": limit})
    except Exception as e:
        if req.answer_id is None:
            raise
        log.exception("answer %s failed", req.answer_id)
        return await _abort(req, deps, INTERNAL_FAILURE, {"code": e.code if isinstance(e, EngineError) else "internal", "detail": repr(e)[:1000]})
    finally:
        RUNNING.pop(req.answer_id or "", None)


async def _abort(req: AskRequest, deps: Deps, reason: str, error: dict) -> Result:
    doc = {"answer_id": req.answer_id, "mode": req.mode, "status": "failed", "request": request_json(req), "headline": reason, "blocks": [], "trust": None}
    await _set(req.answer_id, status="failed", headline=reason, document=doc, error=error)
    async with maker()() as db:
        t = await db.get(Thread, req.thread_id)
        private_to = t.owner_id if t.visibility == "private" else None
    AnswerEvents(req.project_id, req.answer_id, req.thread_id, private_to).publish("answer_failed", reason=reason, kept="nothing")
    await _post(deps, req, "answer", reason, {"answer_id": req.answer_id, "mode": req.mode, "status": "failed"})
    return Result(req.answer_id, "failed", doc)


async def _answer(req: AskRequest, deps: Deps) -> Result:
    t_start = time.monotonic()
    now = deps.now()
    m: Mode = get_mode(req.mode)
    async with maker()() as db:
        if req.answer_id is None:
            await quota.check(db, req.user_id, m.name, now)
        thread = await db.get(Thread, req.thread_id)
        state = dict(thread.state or {})
        private_to = thread.owner_id if thread.visibility == "private" else None
        about, regions = await project_context(db, req.project_id)
        a = await db.get(Answer, req.answer_id) if req.answer_id else None
        if a is None:
            a = Answer(project_id=thread.project_id, thread_id=req.thread_id, message_id=req.message_id, mode=m.name, status="understanding", created_by=req.user_id, parent_id=req.parent_id)
            db.add(a)
        a.status, a.mode = "understanding", m.name
        a.requested_mode = a.requested_mode or m.name
        a.document = {"request": request_json(req)}
        await db.commit()
        answer_id = a.id
        requested = a.requested_mode
    req.answer_id = answer_id
    stop = RUNNING.setdefault(answer_id, asyncio.Event())
    ev = AnswerEvents(req.project_id, answer_id, req.thread_id, private_to)
    gw = BudgetedGateway(deps.gateway, m.llm_tokens, m.llm_calls[1]) if deps.gateway is not None else None

    async def fail(reason: str, kept: str = "nothing", code: str = "failed") -> Result:
        doc = {"answer_id": answer_id, "mode": m.name, "requested_mode": requested, "status": "failed", "request": request_json(req), "headline": reason, "blocks": [], "trust": None}
        await _set(answer_id, status="failed", headline=reason, document=doc, error={"code": code, "detail": reason})
        ev.publish("answer_failed", reason=reason, kept=kept)
        await _post(deps, req, "answer", reason, {"answer_id": answer_id, "mode": m.name, "status": "failed"})
        return Result(answer_id, "failed", doc)

    async def cancelled() -> Result:
        text = "Cancelled before any data was fetched."
        doc = {"answer_id": answer_id, "mode": m.name, "requested_mode": requested, "status": "cancelled", "request": request_json(req), "headline": text, "blocks": [], "trust": None}
        await _set(answer_id, status="cancelled", headline=text, document=doc)
        ev.publish("answer_failed", reason=text, kept="nothing")
        await _post(deps, req, "answer", text, {"answer_id": answer_id, "mode": m.name, "status": "cancelled"})
        return Result(answer_id, "cancelled", doc)

    # ---- understand ----
    if gw is None:
        return await fail("The language model is not configured on this server.", code="llm_not_configured")
    try:
        intent: ResearchIntent = await understand(req.question, gw, now, req.tz, state, [{"name": r["name"], "frame": "earth_geographic"} for r in regions], m.name, answer_id, about)
    except EngineError as e:
        return await fail(e.message, code=e.code)
    if stop.is_set():
        return await cancelled()
    async with maker()() as db:
        db.add(IntentRow(answer_id=answer_id, intent=intent.model_dump(mode="json"), model=getattr(deps.gateway, "model", "unknown"), tokens=gw.tokens))
        await db.commit()
    ev.publish("intent_ready", summary={"kind": intent.kind, "targets": [t.text for t in intent.targets], "time": intent.time.text, "asks": [f"{a.operation} {a.measurand}" for a in intent.asks]}, assumptions=intent.assumptions)

    if intent.kind == "out_of_scope":
        text = f"ICURUS answers questions about {SCOPE}. This one is outside them."
        doc = {"answer_id": answer_id, "mode": m.name, "status": "complete", "headline": text, "blocks": [{"type": "paragraph", "text": text, "refs": []}], "trust": None, "label": "Refusal"}
        await _set(answer_id, status="complete", headline=text, document=doc)
        ev.publish("answer_ready")
        await _post(deps, req, "answer", text, {"answer_id": answer_id, "mode": m.name})
        return Result(answer_id, "complete", doc)
    if m.name == "deep" and intent.kind == "explanatory":
        m = get_mode("mild")  # downgrade protection (p. 34 §9.5); `requested_mode` keeps what was asked
        intent = intent.model_copy(update={"assumptions": [*intent.assumptions, "This is an explanation, so it is answered in Mild form"]})
        await _set(answer_id, mode=m.name)

    # ---- targets ----
    resolved: list[R.Resolved] = []
    for g in req.targets:  # the target chip: already resolved, or text in a frame
        if g.get("geometry") or g.get("coordinates"):
            resolved.append(R.Resolved(g.get("name", ""), g.get("frame", "earth_geographic"), "subject", g.get("name", ""), geometry=g.get("geometry"), coordinates=g.get("coordinates"), source="target chip", region_id=g.get("region_id")))
        elif g.get("text"):
            from icurus.understand.schema import Target as IntentTarget

            intent = intent.model_copy(update={"targets": [IntentTarget(text=g["text"], frame=g.get("frame", "earth_geographic"), role="subject"), *[t for t in intent.targets if t.text != g["text"]]]})
    if resolved:  # the chip wins over the places named in the text
        intent = intent.model_copy(update={"targets": [t for t in intent.targets if t.role != "subject"]})
    for t in intent.targets:
        out = await R.resolve(t, regions, deps.places)
        if isinstance(out, R.Clarify):
            await _set(answer_id, status="waiting_review", document={"request": request_json(req), "answer_id": answer_id, "clarify": {"question": out.question, "options": out.options}})
            await _post(deps, req, "clarify", out.question, {"answer_id": answer_id, "about": "target", "question": out.question, "options": [{k: o[k] for k in ("label", "name", "parent", "frame")} for o in out.options]})
            return Result(answer_id, "waiting_review", {"clarify": out.question}, budget=gw.usage())
        if isinstance(out, R.Resolved):
            resolved.append(out)
    subject = next((r for r in resolved if r.role == "subject"), resolved[0] if resolved else None)
    iv = parse(intent.time, now, req.tz)
    frame = subject.frame if subject else (intent.targets[0].frame if intent.targets else "global")
    contexts = [Context(frame, iv, _area(subject.geometry if subject else None), deps.health, now=now) for _ in intent.asks]

    # ---- select and plan ----
    await _set(answer_id, status="planning")
    sel = await select(intent, m, deps.registry, contexts, gateway=gw if intent.asks else None, answer_id=answer_id)
    for k, sig in (req.overrides.get("choice") or {}).items():  # a chain swapped on the Plan sheet (API-093)
        swap = next((c for c in sel.shortlist.get(int(k), []) if c.root.signature() == sig or c.id == sig), None)
        if swap is not None:
            sel.choice[int(k)] = swap
            sel.reasons[swap.id] = "chosen on the Plan sheet"
    async with maker()() as db:
        trace_id = await store_trace(db, answer_id, sel)
        await db.commit()
    unavailable = {i: "; ".join(sorted({c.reason for c in sel.rejected if c.ask_index == i})[:3]) or "no capability answers it" for i in range(len(intent.asks)) if i not in sel.choice and intent.asks[i].operation != "explain"}
    targets = {i: _target_dict(subject) if subject else None for i in range(len(intent.asks))}
    intervals = {i: iv for i in range(len(intent.asks))}
    chosen_caps = [c for ch in sel.choice.values() for c in ch.caps]
    slow = [c for c in chosen_caps if c.kind == "model" and c.latency_s.p95 > m.wall_hard_s]
    reasons = {c.id: sel.reasons.get(c.id, "") for c in [*sel.choice.values(), *sel.context_chains]}
    plan_preview = {"chains": {str(i): c.root.signature() for i, c in sel.choice.items()}, "context": [c.root.signature() for c in sel.context_chains]}
    ev.publish("plan_ready", plan=plan_preview, budget={"llm_tokens": m.llm_tokens, "wall_s": m.wall_hard_s, "model_calls": m.model_calls}, reasons=reasons, cost={"gpu_seconds": sum(c.cost.gpu_seconds for c in chosen_caps), "data_mb": sum(c.cost.data_mb for c in chosen_caps)}, time_s=max((c.root.p95() for c in sel.choice.values()), default=0))
    if slow and m.name == "base" and not req.confirmed:
        q = f"This needs the {slow[0].title} (about {round(slow[0].latency_s.p95 / 60)} minutes). Run it?"
        await _set(answer_id, status="waiting_review", document={"request": request_json(req), "answer_id": answer_id, "suggestion": q, "plan": plan_preview})
        await _post(deps, req, "clarify", q, {"answer_id": answer_id, "about": "model", "question": q, "options": [{"label": "Run it", "value": "run"}, {"label": "Not now", "value": "cancel"}]})
        return Result(answer_id, "waiting_review", {"suggestion": q}, selection=sel, budget=gw.usage())
    if m.plan_review == "required" and not req.confirmed:
        from icurus.planning.compiler import compile_graph

        plan_id = None
        if sel.choice:
            plan_id = await save_graph(answer_id, compile_graph(sel.choice, sel.context_chains, intent.asks, targets, intervals, m, deps.registry, intent.assumptions), status="waiting_review")
        await _set(answer_id, status="waiting_review", document={"request": request_json(req), "answer_id": answer_id, "plan": plan_preview, "plan_id": plan_id, "trace_ref": trace_id})
        await _post(deps, req, "plan", "Review the plan, then press Run.", {"answer_id": answer_id, "mode": m.name, "plan": plan_preview, "plan_id": plan_id})
        return Result(answer_id, "waiting_review", {"plan": plan_preview}, selection=sel, budget=gw.usage())

    # ---- run within the wall clock ----
    if stop.is_set():
        return await cancelled()
    await _set(answer_id, status="running")
    from icurus.engine.capability import land_runners

    runners = deps.runners or Runners(deps.registry, extra=land_runners(req.project_id, req.user_id, answer_id))
    holder: dict[str, str] = {}

    async def record(r):
        if "graph" in holder:
            await recorder(holder["graph"])(r)

    executor = Executor(deps.registry, runners, req.project_id, emit=ev.executor_emit, cancel=stop, record=record)
    outcome = None
    if sel.choice:
        from icurus.planning.compiler import compile_graph

        try:
            first = compile_graph(sel.choice, sel.context_chains, intent.asks, targets, intervals, m, deps.registry, intent.assumptions)
        except ValueError as e:
            return await fail(str(e))
        holder["graph"] = await save_graph(answer_id, first)
        left = m.wall_hard_s - (time.monotonic() - t_start)
        work = asyncio.create_task(execute_answer(sel, m, deps.registry, executor, targets, intervals, intent.assumptions))
        try:
            outcome = await asyncio.wait_for(asyncio.shield(work), max(0.1, left))
        except TimeoutError:
            stop.set()  # the hard limit: pending and running tasks stop, finished findings stay
            outcome = await work
            unavailable.update({i: f"the {m.name.title()} time limit of {m.wall_hard_s:g} s was reached" for i in sel.choice if i not in outcome.answered})
        for i, why in outcome.unavailable.items():
            unavailable.setdefault(i, why)

    # ---- findings ----
    await _set(answer_id, status="composing")
    findings: list[Finding] = []
    context_findings: list[Finding] = []
    outputs: list[dict] = []
    if outcome is not None:
        for run in outcome.runs:
            for r in run.results.values():
                if r.status == "succeeded" and r.output is not None:
                    outputs.append(r.output)
        for i, run in outcome.answered.items():
            root = run.results[run.graph.roots[i]]
            cap = deps.registry.by_id(root.task.capability)
            srcs = [o.get("source") for o in outputs if "source" in o]
            findings += process(TaskOutput(cap, root.output, root.task.id, i, srcs), intent.audience, validator=validate)
        context_ids = {c.root.cap.id for c in sel.context_chains}
        for run in outcome.runs:
            for r in run.results.values():
                if r.status == "succeeded" and r.task.capability in context_ids and r.task.id not in run.graph.roots.values():
                    context_findings += process(TaskOutput(deps.registry.by_id(r.task.capability), r.output, r.task.id, None), intent.audience, validator=validate)
    findings = cross_source(findings + context_findings)[: len(findings)] if context_findings else cross_source(findings)
    findings.sort(key=lambda f: -f.importance)
    grade_letter, grade_reasons = grade(findings, explanation=intent.kind == "explanatory")
    async with maker()() as db:
        for f in [*findings, *context_findings]:
            db.add(FindingRow(**f.to_row(answer_id)))
        await db.commit()
    for f in findings:
        ev.publish("finding_ready", finding_id=f.id, headline=f.display.sentence)

    # ---- visuals (WP-15) ----
    raws: dict[str, dict] = {}
    if outcome is not None:
        for run in outcome.runs:
            for r in run.results.values():
                if r.status == "succeeded" and r.output is not None:
                    raws[r.task.id] = derive_data(r.output) if "data" in r.output and "source" in r.output else r.output
    visual_notes: list[str] = []
    visuals = compose_visuals(m.name, [*findings, *context_findings] if m.name != "base" else findings, raws, _target_dict(subject) if subject and subject.geometry else None, intent.audience, visual_notes)
    geo = answer_geo(visuals, _target_dict(subject) if subject and subject.geometry else None, visual_notes)
    async with maker()() as db:
        for v in visuals:
            db.add(VisualRow(id=v.id, answer_id=answer_id, spec=v.model_dump(mode="json"), finding_ids=[v.data.finding] if v.data.finding else []))
        await db.commit()
    for v in visuals:
        ev.publish("visual_ready", visual_id=v.id)

    # ---- compose ----
    gaps = [f"Could not answer \"{intent.asks[i].operation} {intent.asks[i].measurand.replace('_', ' ')}\": {why}" for i, why in sorted(unavailable.items())]
    if outcome is not None:
        gaps += [g for run in outcome.runs for g in run.gaps() if g not in gaps]
    upgrade = UPGRADE if m.name == "base" and any(c.scores.get("F", 1) < 0.6 for c in sel.choice.values()) else None
    gaps += [n for n in honesty_notes(findings) if n not in gaps]
    gaps += [n for n in visual_notes if n not in gaps]
    sheet = FactSheet(findings=findings, assumptions=intent.assumptions + iv.assumptions, gaps=gaps)
    method = _method(sel, outputs, iv, deps.registry)
    doc = None
    narrate = deps.narrate or narrate_document
    if gw is not None:
        try:
            doc = await narrate(intent=intent, mode=m, sheet=sheet, context=context_findings, method=method, sources=_sources(outputs), events=ev, gateway=gw, upgrade=upgrade, selection=sel, visuals=visuals, answer_id=answer_id)
        except EngineError as e:
            log.info("narration unavailable (%s); composing deterministically", e.code)
    if doc is None:
        if intent.kind == "explanatory":
            return await fail("Explanations need the language model, which is not available for this answer.")
        doc = compose(intent.question, m.name, findings, method, _sources(outputs), gaps, sheet.assumptions, follow_ups(sel, intent), context_findings, upgrade, visuals)
    status = "complete" if findings or intent.kind == "explanatory" else "failed"
    usage = {**gw.usage(), "chains": len(sel.choice) + len(sel.context_chains), "chain_limit": m.chains[1], "model_calls": sum(1 for c in chosen_caps if c.kind == "model"), "model_call_limit": m.model_calls, "wall_s": round(time.monotonic() - t_start, 2), "wall_limit_s": m.wall_hard_s}
    trust = {"grade": grade_letter, "reasons": grade_reasons} if grade_letter else None
    if stop.is_set():
        status = "cancelled" if not findings else status
    result_id = next((o["result_id"] for o in outputs if o.get("result_id")), None)
    document = {"answer_id": answer_id, "mode": m.name, "requested_mode": requested, "status": status, "request": request_json(req), **doc, "trust": trust, "trace_ref": trace_id, "budget": usage, "upgrade": {"modes": ["mild", "deep"]} if upgrade else None, "geo": geo, "result_id": result_id}
    error = {"code": "no_findings", "detail": "; ".join(gaps)[:2000]} if status == "failed" else None
    await _set(answer_id, status=status, headline=document.get("headline", ""), document=document, grade=grade_letter, error=error)
    async with maker()() as db:
        if holder.get("graph"):
            g = await db.get(TaskGraphRow, holder["graph"])
            g.status = status
            g.budget = {**g.budget, "used": usage}
        t = await db.get(Thread, req.thread_id)
        t.state = remember(t.state, intent, [_target_dict(r) for r in resolved], [f.id for f in findings])
        await db.commit()
    if status == "complete":
        ev.publish("answer_ready")
    else:
        ev.publish("answer_failed", reason=document.get("headline", "No findings"), kept=f"{len(findings)} findings")
    await _post(deps, req, "answer", document.get("headline", ""), {"answer_id": answer_id, "mode": m.name, "status": status, **({"result_id": result_id} if result_id else {})})
    return Result(answer_id, status, document, findings, sel, usage)
