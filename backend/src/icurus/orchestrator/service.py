"""The Ask flow (ICU-VIS-001 §5, ICU-WF-001 WS-02): question, understanding, optional clarification,
plan review, run, checks, answer.

The planning graph is a LangGraph state machine: understand -> (scope | unsupported | resolve place
-> resolve time -> plan). Each node either fills the state or stops with a clarifying question
whose choices resume the graph (ICU-VIS-001 §5.1 rules 1 to 3).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, date, datetime
from typing import TypedDict

from langgraph.graph import END, StateGraph
from shapely.geometry import shape
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from icurus.core.audit import audit
from icurus.core.events import broker
from icurus.db.models import Message, Pipeline, Project, Region, Result, Thread
from icurus.db.session import maker
from icurus.engine.errors import EngineError
from icurus.engine.geo import buffer_km, geodesic_area_km2
from icurus.engine.templates import THEME_DEFAULTS, QueryPlan
from icurus.orchestrator import understand as und
from icurus.orchestrator.explain import explain

log = logging.getLogger("icurus.orchestrator")
DEFAULT_BUFFER_KM = 5.0
THEME_WORDS = {"vegetation": "vegetation change", "water": "water and floods", "terrain": "terrain and landslides", "urban": "urban growth"}
EXAMPLES = {
    "vegetation": "How much vegetation was lost around Joshimath between 2022 and 2024?",
    "water": "Has the area of Dal Lake changed since 2016?",
    "terrain": "Which slopes around Tapovan failed after the 2023 monsoon?",
    "urban": "How much did Pune's built-up area grow since 2018?",
}


# ---------- messages ----------


def message_out(m: Message) -> dict:
    return {"id": m.id, "thread_id": m.thread_id, "seq": m.seq, "role": m.role, "kind": m.kind, "text": m.text, "data": m.data, "author_id": m.author_id, "created_at": m.created_at}


async def publish(db: AsyncSession, t: Thread, m: Message) -> None:
    ev = {"type": "message", "thread": t.id, "message": message_out(m), "status": t.status, "title": t.title}
    if t.visibility == "private":
        ev["to"] = t.owner_id  # private Threads reach only their owner
    channel = t.project_id or await db.scalar(select(Project.id).where(Project.personal_owner_id == t.owner_id))
    if channel:
        broker.publish(channel, ev)


async def add_message(db: AsyncSession, t: Thread, role: str, kind: str, text: str = "", data: dict | None = None, author: str | None = None, status: str | None = None) -> Message:
    seq = (await db.scalar(select(func.max(Message.seq)).where(Message.thread_id == t.id)) or 0) + 1
    m = Message(id=f"{t.id}.m{seq}", thread_id=t.id, seq=seq, role=role, kind=kind, text=text, data=data or {}, author_id=author)
    db.add(m)
    t.updated_at = datetime.now(UTC)
    if status is not None:
        t.status = status
    await db.commit()
    await publish(db, t, m)
    return m


async def update_message(db: AsyncSession, t: Thread, m: Message, status: str | None = None, **data) -> None:
    m.data = {**m.data, **data}
    if status is not None:
        t.status = status
    await db.commit()
    await publish(db, t, m)


# ---------- windows and places ----------

SEASONS = {
    "spring": ((3, 1), (5, 15)),
    "summer": ((6, 1), (8, 31)),
    "monsoon": ((7, 1), (9, 15)),
    "wet": ((7, 1), (9, 15)),
    "autumn": ((10, 1), (11, 15)),
    "post_monsoon": ((10, 1), (11, 15)),
    "winter": ((1, 1), (2, 28)),
    "dry": ((2, 1), (4, 15)),
}


def default_season(lon: float, lat: float) -> tuple[str, str]:
    """A safe default season window, always listed as an assumption (§5.1 rule 1)."""
    if 5 <= lat <= 37 and 60 <= lon <= 100:
        return "post_monsoon", "Post-monsoon windows (1 Oct to 15 Nov) to limit season and cloud effects"
    if lat >= 0:
        return "summer", "Summer windows (1 Jun to 31 Aug), the peak of the growing season"
    return "winter", "Southern summer windows, to stay in the same season"


def window(year: int, season: str, today: date | None = None) -> str:
    today = today or date.today()
    (m1, d1), (m2, d2) = SEASONS[season]
    if season == "winter" and m1 == 1:
        pass
    a, b = date(year, m1, d1), date(year, m2, d2)
    b = min(b, today)
    return f"{a.isoformat()}/{b.isoformat()}"


def last_full_year(season: str, today: date | None = None) -> int:
    today = today or date.today()
    (m2, d2) = SEASONS[season][1]
    return today.year if today >= date(today.year, m2, d2) else today.year - 1


# ---------- the planning graph ----------


class PlanState(TypedDict, total=False):
    question: str
    u: dict
    chip: dict | None
    region: dict | None  # {id, name, geometry, area_km2}
    place: dict | None  # gazetteer match used for the Region
    periods: list[dict]
    assumptions: list[dict]
    stop: dict | None  # {kind: scope|unsupported|clarify|error, ...}
    plan_id: str | None


class Ctx:
    """What graph nodes need from the outside: the database, the Thread and the user."""

    def __init__(self, db: AsyncSession, t: Thread, user_id: str, understanding_msg: Message):
        self.db, self.t, self.user_id, self.umsg = db, t, user_id, understanding_msg

    async def slot(self, label: str, value: str, step: str | None = None) -> None:
        slots = [s for s in self.umsg.data.get("slots", []) if s["label"] != label] + [{"label": label, "value": value}]
        await update_message(self.db, self.t, self.umsg, slots=slots, step=step or self.umsg.data.get("step"))


def build_graph(ctx: Ctx):
    g = StateGraph(PlanState)

    async def n_understand(s: PlanState) -> PlanState:
        if s.get("u"):
            return {}
        regs = (await ctx.db.scalars(select(Region.name).where(Region.project_id == ctx.t.project_id, Region.deleted_at.is_(None)))).all()
        res = (await ctx.db.scalars(select(Result.title).where(Result.project_id == ctx.t.project_id).order_by(Result.created_at.desc()).limit(5))).all()
        context = {"regions": list(regs), "results": list(res), "chip": (s.get("chip") or {}).get("name")}
        u = await asyncio.to_thread(und.understand, s["question"], context)
        return {"u": u.model_dump()}

    def route_scope(s: PlanState) -> str:
        u = s["u"]
        if not u["in_scope"]:
            return "scope"
        if u["intent"] not in ("change_quantification", "comparison"):
            return "unsupported"
        return "place"

    async def n_scope(s: PlanState) -> PlanState:
        return {"stop": {"kind": "scope"}}

    async def n_unsupported(s: PlanState) -> PlanState:
        return {"stop": {"kind": "unsupported"}}

    async def n_place(s: PlanState) -> PlanState:
        if s.get("region") or s.get("place"):
            return {}
        u = s["u"]
        db = ctx.db
        if s.get("chip"):
            r = await db.get(Region, s["chip"]["id"])
            if r and not r.deleted_at:
                await ctx.slot("Place", r.name)
                return {"region": _reg(r)}
        if u.get("region_name_match"):
            r = await db.scalar(select(Region).where(Region.project_id == ctx.t.project_id, Region.deleted_at.is_(None), func.lower(Region.name) == u["region_name_match"].lower()))
            if r:
                await ctx.slot("Place", r.name)
                return {"region": _reg(r)}
        if not u.get("place_text"):
            regs = (await db.scalars(select(Region).where(Region.project_id == ctx.t.project_id, Region.deleted_at.is_(None)).order_by(Region.created_at.desc()).limit(3))).all()
            choices = [{"id": f"region:{r.id}", "label": r.name} for r in regs] + [{"id": "draw", "label": "I will draw it"}]
            return {"stop": {"kind": "clarify", "slot": "place", "question": "Where should I look?", "reason": "The question does not name a place, and there is no safe default.", "choices": choices}}
        from icurus.api.routes.regions import find_places

        try:
            matches = await find_places(u["place_text"])
        except Exception as e:
            raise EngineError("provider_busy", "The place search is busy.", retry_after=8) from e
        if not matches:
            return {"stop": {"kind": "clarify", "slot": "place", "question": f"I could not find “{u['place_text']}”. Where is it?", "reason": "The gazetteer has no place with that name.", "choices": [{"id": "draw", "label": "I will draw it"}]}}
        distinct = _distinct(matches)
        if len(distinct) > 1:
            choices = [{"id": f"place:{i}", "label": f"{m['name']} ({m['type']}{', ' + m['parent'].split(',')[0] if m['parent'] else ''})", "geometry": m["geometry"], "area_km2": m["area_km2"]} for i, m in enumerate(distinct[:3])]
            choices.append({"id": "draw", "label": "I will draw it"})
            return {"stop": {"kind": "clarify", "slot": "place", "question": f"Which “{u['place_text']}” do you mean?", "reason": "Several places have this name.", "choices": choices, "matches": distinct[:3]}}
        return {"place": distinct[0]}

    async def n_extent(s: PlanState) -> PlanState:
        """A place becomes a Region: its own polygon, or a buffer when the user said "around" or the
        place has no real extent (a town recorded as a point)."""
        if s.get("region"):
            return {}
        p = s["place"]
        u = s["u"]
        assumptions = list(s.get("assumptions") or [])
        pointlike = p["area_km2"] < 1.0 or p["geometry"]["type"] == "Polygon" and _is_bbox(p["geometry"]) and p["type"] in ("town", "village", "city", "hamlet", "suburb", "place")
        db = ctx.db
        base = Region(project_id=ctx.t.project_id, name=p["name"], geometry=p["geometry"], bbox=list(shape(p["geometry"]).bounds), area_km2=p["area_km2"], source="place", source_detail=f"{p['type']}{', ' + p['parent'] if p['parent'] else ''} (OpenStreetMap {p['osm']})", created_by=ctx.user_id)
        db.add(base)
        await db.flush()
        await ctx.slot("Place", f"{p['name']}{', ' + p['parent'].split(',')[0] if p['parent'] else ''}")
        km = u.get("buffer_km")
        if km is None and (u.get("around") or pointlike):
            km = DEFAULT_BUFFER_KM
            assumptions.append({"field": "buffer_km", "text": f"“{'Around ' if u.get('around') else ''}{p['name']}” = {km:g} km buffer", "value": km, "base_region": base.id})
        if km:
            geom = buffer_km(p["geometry"], km)
            r = Region(project_id=ctx.t.project_id, name=f"{p['name']}, {km:g} km buffer", geometry=geom, bbox=list(shape(geom).bounds), area_km2=geodesic_area_km2(geom), source="buffer", source_detail=f"Buffer of {km:g} km around {p['name']} ({p['type']})", parent_id=base.id, created_by=ctx.user_id)
            db.add(r)
            await db.flush()
        else:
            r = base
        audit(db, "region.created", actor=ctx.user_id, project=ctx.t.project_id, target=r.id, source="question")
        await db.commit()
        return {"region": _reg(r), "assumptions": assumptions}

    async def n_time(s: PlanState) -> PlanState:
        if s.get("periods"):
            return {}
        u = s["u"]
        c = shape(s["region"]["geometry"]).centroid
        season, why = default_season(c.x, c.y)
        proj_defaults = ((await ctx.db.get(Project, ctx.t.project_id)).settings or {}).get("defaults", {})
        if proj_defaults.get("season"):
            season = proj_defaults["season"]
            why = f"{_season_word(season).capitalize()} windows, the Project default set by its Owners"
        slots = u.get("periods") or []
        years = [p for p in slots if p.get("year") or p.get("start")]
        assumptions = list(s.get("assumptions") or [])
        if len(years) < 2:
            y = last_full_year(season)
            if len(years) == 1 and years[0].get("year") and years[0]["year"] < y:
                years = [years[0], {"year": y, "season": years[0].get("season")}]
                assumptions.append({"field": "periods", "text": f"Compared with {y}, the latest full season", "value": y})
            else:
                choices = [{"id": f"years:{a}:{b}", "label": f"{a} and {b}", "suggested": i == 0} for i, (a, b) in enumerate([(y - 2, y), (y - 1, y), (y - 5, y)])]
                return {"stop": {"kind": "clarify", "slot": "time", "question": "Which two years should I compare?", "reason": "A change needs two periods, and the question gives fewer.", "choices": choices}}
        out = []
        for label, p in zip(("before", "after"), years[:2], strict=False):
            if p.get("start") and p.get("end"):
                w = f"{p['start']}/{p['end']}"
            else:
                w = window(int(p.get("year") or str(p["start"])[:4]), p.get("season") or season)
            out.append({"label": label, "window": w})
        if not any(p.get("season") for p in years) and not any(p.get("start") for p in years):
            assumptions.append({"field": "season", "text": why, "value": season})
        await ctx.slot("Periods", " and ".join(f"{_season_word(years[i].get('season') or season)} {years[i].get('year') or str(years[i].get('start'))[:4]}" for i in range(2)))
        return {"periods": out, "assumptions": assumptions}

    async def n_plan(s: PlanState) -> PlanState:
        u = s["u"]
        await ctx.slot("Theme", THEME_WORDS[u["theme"]], step="Choosing data and checks")
        d = THEME_DEFAULTS[u["theme"]]
        proj_defaults = ((await ctx.db.get(Project, ctx.t.project_id)).settings or {}).get("defaults", {})
        sources = u.get("sources") or [proj_defaults.get("source") or "sentinel-2-l2a", "cop-dem-glo-30"]
        plan = QueryPlan(
            intent="change_quantification",
            theme=u["theme"],
            region={"ref": f"region:{s['region']['id']}", "resolved_from": u.get("place_text") or s["region"]["name"]},
            periods=s["periods"],
            measure={"index": u.get("index") or d["index"], "threshold": abs(u["threshold"]) if u.get("threshold") is not None else d["threshold"]},
            sources=sources,
            max_cloud=u.get("max_cloud") or proj_defaults.get("max_cloud") or 20,
            min_slope_deg=u.get("min_slope_deg"),
            assumptions=s.get("assumptions") or [],
            title=(u.get("title") or d["title"])[:60],
        )
        from icurus.api.routes.science import create_plan

        try:
            pl = await create_plan(ctx.db, ctx.t.project_id, ctx.user_id, plan, ctx.t.id)
        except Exception as e:
            from icurus.core.errors import ApiError

            if isinstance(e, ApiError):
                return {"stop": {"kind": "error", "code": e.code, "message": e.message}}
            raise
        await ctx.db.commit()
        return {"plan_id": pl.id}

    g.add_node("understand", n_understand)
    g.add_node("scope", n_scope)
    g.add_node("unsupported", n_unsupported)
    g.add_node("place", n_place)
    g.add_node("extent", n_extent)
    g.add_node("time", n_time)
    g.add_node("plan", n_plan)
    g.set_entry_point("understand")
    g.add_conditional_edges("understand", route_scope, {"scope": "scope", "unsupported": "unsupported", "place": "place"})
    g.add_edge("scope", END)
    g.add_edge("unsupported", END)
    stop_or = lambda nxt: lambda s: END if s.get("stop") else nxt
    g.add_conditional_edges("place", lambda s: END if s.get("stop") else ("time" if s.get("region") else "extent"), {END: END, "time": "time", "extent": "extent"})
    g.add_conditional_edges("extent", stop_or("time"), {END: END, "time": "time"})
    g.add_conditional_edges("time", stop_or("plan"), {END: END, "plan": "plan"})
    g.add_edge("plan", END)
    return g.compile()


def _reg(r: Region) -> dict:
    return {"id": r.id, "name": r.name, "geometry": r.geometry, "area_km2": r.area_km2}


def _is_bbox(geom: dict) -> bool:
    ring = geom["coordinates"][0]
    return len(ring) == 5 and len({round(x, 6) for x, _ in ring}) == 2


def _distinct(matches: list[dict]) -> list[dict]:
    """Matches that are really different places (not the same place twice at different levels
    sharing a name and parent) are offered as choices (§5.1 rule 3)."""
    out = []
    for m in matches:
        if any(o["name"] == m["name"] and abs(o["lat"] - m["lat"]) < 0.05 and abs(o["lon"] - m["lon"]) < 0.05 for o in out):
            continue
        out.append(m)
    # one clear match: the first is a settlement or area and the rest are far smaller features
    return out


def _season_word(s: str) -> str:
    return {"post_monsoon": "autumn", "wet": "monsoon"}.get(s, s)


# ---------- entry points ----------


async def _thread(db: AsyncSession, tid: str) -> Thread:
    return await db.get(Thread, tid)


async def handle_question(thread_id: str, user_id: str, question: str, chip: dict | None = None) -> None:
    """Runs the planning graph for a question. Each outcome is one assistant message."""
    async with maker()() as db:
        t = await _thread(db, thread_id)
        umsg = await add_message(db, t, "assistant", "understanding", data={"slots": [], "step": "Understanding the question", "done": False}, status="Understanding the question")
        ctx = Ctx(db, t, user_id, umsg)
        state: PlanState = {"question": question, "chip": chip}
        await _run_graph(ctx, state)


async def _run_graph(ctx: Ctx, state: PlanState) -> None:
    db, t = ctx.db, ctx.t
    try:
        out = await build_graph(ctx).ainvoke(state)
    except EngineError as e:
        await update_message(db, t, ctx.umsg, done=True, step=None)
        await add_message(db, t, "assistant", "error", e.message, {"code": e.code, "retry_after": e.retry_after, "recovery": [{"id": "retry", "label": "Try now"}] if e.code in ("provider_busy", "model_unavailable") else [], "question": state.get("question")}, status="Stopped: " + e.message[:100])
        return
    except Exception:
        log.exception("planning failed")
        await update_message(db, t, ctx.umsg, done=True, step=None)
        await add_message(db, t, "assistant", "error", "Something went wrong while planning. Your question is kept.", {"code": "server_error", "recovery": [{"id": "retry", "label": "Try again"}], "question": state.get("question")}, status="Stopped")
        return
    await update_message(db, t, ctx.umsg, done=True, step=None)
    stop = out.get("stop")
    u = out.get("u") or {}
    if stop and stop["kind"] == "scope":
        themes = u.get("nearest_themes") or ["vegetation", "water", "terrain", "urban"]
        text = u.get("scope_reason") or "ICURUS works with satellite data of the land surface."
        await add_message(db, t, "assistant", "scope", _strip_numbers(text), {"themes": [{"id": th, "label": THEME_WORDS[th].capitalize(), "example": EXAMPLES[th]} for th in themes]}, status="Out of scope")
    elif stop and stop["kind"] == "unsupported":
        await add_message(db, t, "assistant", "scope", "This release measures change between two periods. Asking for the state at one date or a series over years is not available yet.", {"themes": [], "suggest": "Ask for the change between two years instead.", "unsupported": u.get("intent")}, status="Not available yet")
    elif stop and stop["kind"] == "clarify":
        t.state = {"pending": {"state": {k: v for k, v in out.items() if k in ("question", "u", "chip", "region", "periods", "assumptions", "place")}, "slot": stop["slot"], "matches": stop.get("matches")}}
        await add_message(db, t, "assistant", "clarify", stop["question"], {"reason": stop["reason"], "choices": stop["choices"], "chosen": None, "slot": stop["slot"]}, status="Waiting for your answer")
    elif stop and stop["kind"] == "error":
        await add_message(db, t, "assistant", "error", stop["message"], {"code": stop["code"], "recovery": []}, status="Stopped: " + stop["message"][:100])
    elif out.get("plan_id"):
        t.state = {"plan_id": out["plan_id"]}
        if t.title == "New thread":
            t.title = (u.get("title") or "Question")[:60] + (f" around {out['region']['name'].split(',')[0]}" if out.get("region") else "")
            await db.commit()
        await add_message(db, t, "assistant", "plan", "", {"plan_id": out["plan_id"]}, status="Plan waiting for review")


async def choose(thread_id: str, message_id: str, choice_id: str, user_id: str) -> None:
    """A clarifying answer or a recovery choice resumes planning (one interaction, WS-02.d, WS-02.l)."""
    async with maker()() as db:
        t = await _thread(db, thread_id)
        m = await db.get(Message, message_id)
        await update_message(db, t, m, chosen=choice_id)
        if m.kind == "error":
            await _recover(db, t, m, choice_id, user_id)
            return
        pending = (t.state or {}).get("pending") or {}
        state: PlanState = dict(pending.get("state") or {})
        if choice_id.startswith("region:"):
            r = await db.get(Region, choice_id.split(":", 1)[1])
            state["region"] = _reg(r)
        elif choice_id.startswith("place:"):
            state["place"] = (pending.get("matches") or [])[int(choice_id.split(":")[1])]
        elif choice_id.startswith("years:"):
            _, a, b = choice_id.split(":")
            u = dict(state["u"])
            u["periods"] = [{"label": "before", "year": int(a)}, {"label": "after", "year": int(b)}]
            state["u"] = u
        elif choice_id.startswith("drawn:"):
            r = await db.get(Region, choice_id.split(":", 1)[1])
            state["region"] = _reg(r)
        else:
            return
        t.state = {}
        umsg = await add_message(db, t, "assistant", "understanding", data={"slots": [], "step": "Planning", "done": False}, status="Planning")
        await _run_graph(Ctx(db, t, user_id, umsg), state)


async def _recover(db: AsyncSession, t: Thread, m: Message, choice_id: str, user_id: str) -> None:
    from icurus.api.routes.science import create_plan

    if choice_id == "retry":
        q = m.data.get("question")
        if q:
            umsg = await add_message(db, t, "assistant", "understanding", data={"slots": [], "step": "Understanding the question", "done": False}, status="Understanding the question")
            await _run_graph(Ctx(db, t, user_id, umsg), {"question": q})
        return
    pl = await db.get(Pipeline, m.data.get("plan_id"))
    if not pl:
        return
    rec = next((r for r in m.data.get("recovery", []) if r["id"] == choice_id), None)
    if not rec:
        return
    base = {k: v for k, v in pl.plan.items() if k in QueryPlan.model_fields}
    for k, v in rec["patch"].items():
        base[k] = v
    plan = QueryPlan.model_validate(base)
    new = await create_plan(db, t.project_id, user_id, plan, t.id, parent=pl if pl.status == "executed" else None)
    await db.commit()
    await add_message(db, t, "assistant", "plan", "", {"plan_id": new.id, "recovered_from": pl.id}, status="Plan waiting for review")


async def on_run_started(db: AsyncSession, pl: Pipeline, result_id: str, job_id: str) -> None:
    """The plan card turns into a progress card in place (WS-02.g)."""
    if not pl.thread_id:
        return
    t = await db.get(Thread, pl.thread_id)
    m = await db.scalar(select(Message).where(Message.thread_id == t.id, Message.kind == "plan").order_by(Message.seq.desc()))
    if m:
        await update_message(db, t, m, status="Running", result_id=result_id, job_id=job_id, plan_id=pl.id)


async def on_result(result_id: str) -> None:
    """When a run from a Thread completes, the assistant answers with cited values (WS-02.i)."""
    async with maker()() as db:
        r = await db.get(Result, result_id)
        if not r or not r.thread_id:
            return
        t = await db.get(Thread, r.thread_id)
        pl = await db.get(Pipeline, r.pipeline_id)
        if r.status != "complete":
            await _failed(db, t, r, pl)
            return
        q = await db.scalar(select(Message.text).where(Message.thread_id == t.id, Message.role == "user").order_by(Message.seq.desc()))
        region = await db.get(Region, r.region_id) if r.region_id else None
        data = {"values": r.values, "checks": r.checks, "grade": r.grade, "evidence": {"data": [{"date": d.get("date")} for d in (r.evidence or {}).get("data", [])]}}
        sentences = await asyncio.to_thread(explain, data, q or "", region.name if region else "the Region", r.values.get("measure", "change"))
        await add_message(db, t, "assistant", "answer", " ".join(s["text"] for s in sentences), {"result_id": r.id, "sentences": sentences, "grade": r.grade}, status=f"Answer ready · grade {r.grade}")


async def _failed(db: AsyncSession, t: Thread, r: Result, pl: Pipeline) -> None:
    """WS-02.l: the error in the user's terms, with one-click recoveries that rewrite the plan."""
    if r.status == "cancelled":
        await add_message(db, t, "assistant", "error", "The run was cancelled. No Result was created; your plan is kept.", {"code": "cancelled", "plan_id": pl.id, "recovery": []}, status="Cancelled")
        return
    err = r.error or {}
    rec = []
    plan = pl.plan
    if err.get("code") == "no_scene":
        if plan.get("max_cloud", 20) < 40:
            rec.append({"id": "cloud40", "label": "Allow up to 40 % cloud", "patch": {"max_cloud": 40}})
        rec.append({"id": "widen", "label": "Widen both windows by a month", "patch": {"periods": [_widen(p) for p in plan["periods"]]}})
        if plan.get("theme") == "water" and "sentinel-1-rtc" not in plan.get("sources", []):
            rec.append({"id": "radar", "label": "Use radar instead (Sentinel-1)", "patch": {"sources": ["sentinel-1-rtc", "cop-dem-glo-30"]}})
    text = err.get("message") or "The run stopped."
    if err.get("recovery"):
        text += f" {err['recovery']}"
    await add_message(db, t, "assistant", "error", text, {"code": err.get("code"), "step": err.get("step"), "plan_id": pl.id, "result_id": r.id, "recovery": rec, "note": "No Result was created. Your plan is kept as a draft."}, status="Stopped: " + (err.get("message") or "")[:80])


def _widen(p: dict) -> dict:
    a, b = (date.fromisoformat(x) for x in p["window"].split("/"))
    a2 = date(a.year, max(1, a.month - 1), 1)
    b2 = min(date(b.year, min(12, b.month + 1), 28), date.today())
    return {"label": p["label"], "window": f"{a2.isoformat()}/{b2.isoformat()}"}


def _strip_numbers(text: str) -> str:
    """R-9: a scope answer contains no quantitative value."""
    import re

    return re.sub(r"\b\d+(?:[.,]\d+)?\s*(%|km²|km2|km|ha|m)?", "", text).replace("  ", " ").strip()

