"""Threads (WS-02): private by default; shared Threads are the Project's group discussion (D-4)."""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select

from icurus.api.deps import AsEditor, AsViewer, CurrentUser, Db
from icurus.core.audit import audit
from icurus.core.errors import ApiError, forbidden, not_found
from icurus.core.notify import notify
from icurus.db.models import Message, Project, Region, Thread, ThreadRead, User
from icurus.orchestrator import service

router = APIRouter(tags=["threads"])
_tasks: set[asyncio.Task] = set()

log = logging.getLogger(__name__)

def _task_done(task: asyncio.Task) -> None:
    _tasks.discard(task)

    try:
        task.result()
    except asyncio.CancelledError:
        log.warning("Background task was cancelled")
    except Exception:
        log.exception("Background thread task failed")


def _spawn(coro) -> None:
    task = asyncio.create_task(coro)
    _tasks.add(task)
    task.add_done_callback(_task_done)


def thread_out(t: Thread, last: Message | None = None, unread: bool = False, results: list[str] | None = None) -> dict:
    return {
        "id": t.id,
        "title": t.title,
        "visibility": t.visibility,
        "owner_id": t.owner_id,
        "status": t.status,
        "updated_at": t.updated_at,
        "created_at": t.created_at,
        "last": {"text": (last.text or last.kind)[:140], "author_id": last.author_id, "role": last.role} if last else None,
        "unread": unread,
        "results": results or [],
    }


async def _visible(db: Db, p: Project, user_id: str, tid: str) -> Thread:
    """The Thread, checked against the Project in the path and the user: a Thread never answers
    through another Project, and an independent chat only through its owner's own workspace."""
    t = await db.get(Thread, tid)
    if not t:
        raise not_found("This Thread")
    if t.id.startswith("th_showcase_"):
        return t
    if t.project_id != p.scope or (p.personal and t.owner_id != user_id):
        raise not_found("This Thread")
    if t.visibility == "private" and t.owner_id != user_id:
        raise forbidden("This Thread is private to another member.")
    return t


def _in_scope(p: Project, user_id: str):
    if p.personal:
        return [Thread.project_id.is_(None), Thread.owner_id == user_id]
    return [Thread.project_id == p.id, or_(Thread.visibility == "shared", Thread.owner_id == user_id)]


@router.get("/projects/{project_id}/threads")
async def list_threads(pm: AsViewer, user: CurrentUser, db: Db):
    p, _ = pm
    rows = list((await db.scalars(select(Thread).where(*_in_scope(p, user.id)).order_by(Thread.updated_at.desc()))).all())
    out = []
    for t in rows:
        last = await db.scalar(select(Message).where(Message.thread_id == t.id).order_by(Message.seq.desc()).limit(1))
        read = await db.get(ThreadRead, (t.id, user.id))
        out.append(thread_out(t, last, unread=bool(last and last.author_id != user.id and (read.seq if read else 0) < last.seq and t.visibility == "shared")))
    return out


DEFAULT_TITLES = ("New thread", "New chat")


class ThreadIn(BaseModel):
    title: str = Field("New chat", max_length=160)
    #: New Chat pressed twice opens the same empty conversation instead of leaving empties behind
    reuse_empty: bool = False


@router.post("/projects/{project_id}/threads", status_code=201)
async def new_thread(body: ThreadIn, pm: AsViewer, user: CurrentUser, db: Db):
    p, _ = pm
    if body.reuse_empty:
        has_messages = select(Message.id).where(Message.thread_id == Thread.id).exists()
        empty = await db.scalar(select(Thread).where(*_in_scope(p, user.id), Thread.owner_id == user.id, ~has_messages).order_by(Thread.created_at.desc()).limit(1))
        if empty:
            return thread_out(empty)
    t = Thread(project_id=p.scope, title=body.title or "New chat", visibility="private", owner_id=user.id)
    db.add(t)
    await db.commit()
    return thread_out(t)


@router.get("/projects/{project_id}/threads/{thread_id}")
async def get_thread(thread_id: str, pm: AsViewer, user: CurrentUser, db: Db):
    p, _ = pm
    t = await _visible(db, p, user.id, thread_id)
    msgs = (await db.scalars(select(Message).where(Message.thread_id == t.id).order_by(Message.seq))).all()
    if msgs:
        read = await db.get(ThreadRead, (t.id, user.id))
        if read:
            read.seq = msgs[-1].seq
        else:
            db.add(ThreadRead(thread_id=t.id, user_id=user.id, seq=msgs[-1].seq))
        await db.commit()
    ids = {m.author_id for m in msgs if m.author_id}
    people = {u.id: {"id": u.id, "name": u.name, "initials": u.initials} for u in (await db.scalars(select(User).where(User.id.in_(ids)))).all()} if ids else {}
    results = sorted({m.data.get("result_id") for m in msgs if m.data.get("result_id")})
    return {**thread_out(t, results=results), "messages": [service.message_out(m) for m in msgs], "people": people}


class TargetIn(BaseModel):
    frame: str = "earth_geographic"
    text: str


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    region_id: str | None = None  # deprecated: an Earth target (the Region's id is its Target id)
    # ICU-BE-003 API-087: a research mode sends the question to the new pipeline (G-34)
    mode: Literal["basic", "base", "mild", "deep"] | None = None
    targets: list[str | TargetIn] = []
    tz: str = "UTC"
    #: Deep Research normally waits on its Plan sheet; the user can choose to skip that review
    auto_run: bool = False

    @field_validator("mode")
    @classmethod
    def _mode(cls, v: str | None) -> str | None:
        return "base" if v == "basic" else v  # "Basic" is the name people see; "base" is stored


async def _targets(db: Db, project_id: str, body: MessageIn) -> list[dict]:
    from icurus.db.models import Target

    out: list[dict] = []
    ids = [t for t in body.targets if isinstance(t, str)] + ([body.region_id] if body.region_id else [])
    for tid in ids:
        t = await db.get(Target, tid)
        if t and t.project_id == project_id:
            out.append({"name": t.name, "frame": t.frame, "geometry": t.geometry, "coordinates": t.coordinates, "region_id": t.region_id})
            continue
        r = await db.get(Region, tid)  # a Region drawn after migration 0007 has no Target row yet
        if r and r.project_id == project_id and not r.deleted_at:
            out.append({"name": r.name, "frame": "earth_geographic", "geometry": r.geometry, "coordinates": None, "region_id": r.id})
    out += [{"frame": t.frame, "text": t.text} for t in body.targets if isinstance(t, TargetIn)]
    return out


async def start_research(db: Db, t: Thread, project_id: str, user_id: str, question: str, mode: str, message_id: str, targets: list[dict], tz: str, auto_run: bool = False) -> tuple[str, Message]:
    """Creates the answer row and the reply it will fill, so the run is on record, and survives a
    reload, from the first moment. `project_id` is where its Regions and land Results are stored:
    the Thread's Project, or for an independent chat the user's personal workspace."""
    from icurus.conversation.service import AskRequest, Deps, answer, request_json
    from icurus.db.models import Answer
    from icurus.llm.gateway import gateway
    from icurus.workers.health import states

    req = AskRequest(project_id, t.id, user_id, question, mode, message_id, tz, confirmed=auto_run, targets=targets)
    a = Answer(project_id=t.project_id, thread_id=t.id, message_id=message_id, mode=mode, requested_mode=mode, status="queued", created_by=user_id, document={"request": request_json(req)})
    db.add(a)
    await db.commit()
    req.answer_id = a.id
    reply = await service.add_message(db, t, "assistant", "answer", "", {"answer_id": a.id, "mode": mode, "status": "queued"})
    req.reply_message_id = reply.id
    a.document = {"request": request_json(req)}
    await db.commit()
    try:
        g = gateway()
    except Exception:  # noqa: BLE001 - the service fails the answer with the reason
        g = None

    async def go():
        await answer(req, Deps(gateway=g, health=await states()))

    _spawn(go())
    return a.id, reply


QUESTION = re.compile(r"\?\s*$|^(how|what|where|when|which|has|have|did|does|is|are|was|were|can|could|show|map|measure|compare|find)\b", re.IGNORECASE)


@router.post("/projects/{project_id}/threads/{thread_id}/messages", status_code=201)
async def post_message(thread_id: str, body: MessageIn, pm: AsViewer, user: CurrentUser, db: Db):
    """In a private Thread every message goes to the assistant. In a shared Thread members talk to
    each other; a message addressed to @ICURUS, or written as a question, goes to the assistant too
    (WS-02.m). Viewers may talk but not ask (asking can run compute)."""
    p, m = pm
    t = await _visible(db, p, user.id, thread_id)
    text = body.text.strip()
    if not text:
        raise ApiError(422, "invalid", "Write a message first.")
    addressed = t.visibility == "private" or text.lower().startswith("@icurus") or bool(QUESTION.search(text))
    chip = None
    if body.region_id:
        r = await db.get(Region, body.region_id)
        if r and r.project_id == p.id and not r.deleted_at:
            chip = {"id": r.id, "name": r.name}
    if addressed and m.role.value == "viewer":
        raise ApiError(403, "role", "Viewers can read and comment.")
    # the legacy land flow needs a Project; an independent chat always takes the research pipeline
    mode = body.mode or ("base" if p.personal else None)
    if addressed and mode:
        from icurus.conversation import quota

        await quota.check(db, user.id, mode)  # before the message is stored, so a refused question leaves nothing behind
    if t.title in DEFAULT_TITLES:
        t.title = text[:80]
    msg = await service.add_message(db, t, "user", "text", text, {"region": chip} if chip else {}, author=user.id)
    for mention in re.findall(r"@([\w.]+)", text):
        if mention.lower() == "icurus" or t.visibility != "shared":
            continue
        who = next((x.user for x in p.memberships if x.user.name.lower().replace(" ", "").startswith(mention.lower())), None)
        if who and who.id != user.id:
            await notify(db, who.id, "mentioned_thread", f"{user.name} mentioned you in {t.title}", f"/projects/{p.id}?left=threads&thread={msg.id}", p.id, target=f"thread:{t.id}")
    await db.commit()
    if addressed:
        question = re.sub(r"^@icurus[:,]?\s*", "", text, flags=re.IGNORECASE)
        if mode:
            aid, reply = await start_research(db, t, p.id, user.id, question, mode, msg.id, await _targets(db, p.id, body), body.tz, body.auto_run)
            return {**service.message_out(msg), "answer_id": aid, "reply": service.message_out(reply)}
        _spawn(service.handle_question(t.id, user.id, question, chip))
    return service.message_out(msg)


class ChoiceIn(BaseModel):
    choice: str = Field(min_length=1, max_length=80)


@router.post("/projects/{project_id}/threads/{thread_id}/messages/{message_id}/choose", status_code=202)
async def choose(thread_id: str, message_id: str, body: ChoiceIn, pm: AsEditor, user: CurrentUser, db: Db):
    p, _ = pm
    t = await _visible(db, p, user.id, thread_id)
    msg = await db.get(Message, message_id)
    if not msg or msg.thread_id != t.id or msg.kind not in ("clarify", "error"):
        raise not_found("This question")
    if msg.data.get("chosen") and msg.kind == "clarify":
        raise ApiError(409, "already_answered", "This question was already answered.")
    if msg.data.get("answer_id"):  # a research answer: a target to pick, or "Run it?" (API-088)
        return await _choose_research(db, t, msg, body.choice, user.id, p.id)
    _spawn(service.choose(t.id, msg.id, body.choice, user.id))
    return {"status": "planning"}


async def _choose_research(db: Db, t: Thread, msg: Message, choice: str, user_id: str, project_id: str) -> dict:
    from icurus.api.routes.answers import start_answer
    from icurus.db.models import Answer

    a = await db.get(Answer, msg.data["answer_id"])
    if a is None:
        raise not_found("This answer")
    msg.data = {**msg.data, "chosen": choice}
    about = msg.data.get("about")
    if about == "model" and choice == "cancel":
        a.status = "cancelled"
        await db.commit()
        return {"status": "cancelled", "answer_id": a.id}
    overrides = None
    if about == "target":
        options = ((a.document or {}).get("clarify") or {}).get("options", [])
        pick = next((o for o in options if choice in (o.get("label"), o.get("name"))), None)
        if pick is None:
            raise ApiError(422, "invalid_choice", "That is not one of the options.")
        req = a.document["request"]
        a.document = {**a.document, "request": {**req, "targets": [{"name": pick["label"], "frame": pick.get("frame", "earth_geographic"), "geometry": pick.get("geometry")}]}}
    await db.commit()
    await start_answer(db, a, project_id, user_id, a.mode, about == "model", None, overrides, new_row=False)
    return {"status": "planning", "answer_id": a.id}


class ThreadPatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=160)
    visibility: str | None = Field(None, pattern="^(private|shared)$")
    confirm: bool = False
    notify: bool = True


@router.patch("/projects/{project_id}/threads/{thread_id}")
async def patch_thread(thread_id: str, body: ThreadPatch, pm: AsViewer, user: CurrentUser, db: Db):
    """WS-02.n: a private Thread becomes shared only with explicit confirmation, including earlier
    messages. Making a shared Thread private hides it but keeps its Results."""
    p, _ = pm
    t = await _visible(db, p, user.id, thread_id)
    if t.owner_id != user.id:
        raise forbidden("Only the person who started this Thread can change it.")
    if p.personal and body.visibility == "shared":
        raise ApiError(409, "independent_chat", "An independent chat has no Project to share with.")
    if body.title:
        t.title = body.title
    if body.visibility and body.visibility != t.visibility:
        if body.visibility == "shared" and not body.confirm:
            raise ApiError(409, "confirm_share", "All members will see every message, including earlier ones.")
        t.visibility = body.visibility
        audit(db, f"thread.{body.visibility}", actor=user.id, project=p.id, target=t.id)
        if body.visibility == "shared" and body.notify:
            for mem in p.memberships:
                if mem.user_id != user.id:
                    await notify(db, mem.user_id, "thread_shared", f"{user.name} shared the Thread “{t.title}”", f"/projects/{p.id}?left=threads&thread={t.id}", p.id)
    t.updated_at = datetime.now(UTC)
    await db.commit()
    return thread_out(t)


@router.get("/projects/{project_id}/threads-count")
async def count(pm: AsViewer, user: CurrentUser, db: Db):
    p, _ = pm
    n = await db.scalar(select(func.count()).select_from(Thread).where(*_in_scope(p, user.id)))
    return {"count": n}
