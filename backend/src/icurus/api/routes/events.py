"""WS /projects/{id}/events: progress events, presence and notifications (ICU-VIS-001 §12)."""

import asyncio
import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from icurus.api.deps import COOKIE
from icurus.core.events import broker
from icurus.core.security import session_user
from icurus.db.models import Project, project_load
from icurus.db.session import maker

router = APIRouter()


@router.websocket("/projects/{project_id}/events")
async def events(ws: WebSocket, project_id: str):
    raw = ws.cookies.get(COOKIE) or ws.query_params.get("token")
    async with maker()() as db:
        user = await session_user(db, raw)
        p = await db.get(Project, project_id, options=project_load()) if user else None
        member = p and not p.deleted_at and any(m.user_id == user.id for m in p.memberships)
    if not member:
        await ws.close(code=4403)
        return
    await ws.accept()
    q = broker.subscribe(project_id)
    hello = {"type": "presence", "user": {"id": user.id, "name": user.name, "initials": user.initials}, "state": "online"}
    broker.publish(project_id, hello)

    async def pump_in():
        # the client may send presence updates (selection) and pings
        while True:
            msg = await ws.receive_text()
            try:
                data = json.loads(msg)
            except ValueError:
                continue
            if data.get("type") == "presence":
                broker.publish(project_id, {"type": "presence", "user": hello["user"], "state": "online", "sel": data.get("sel")})

    reader = asyncio.create_task(pump_in())
    try:
        while True:
            get = asyncio.create_task(q.get())
            done, _ = await asyncio.wait({get, reader}, timeout=25, return_when=asyncio.FIRST_COMPLETED)
            if reader in done:
                get.cancel()
                break
            if get in done:
                ev = get.result()
                # events addressed to one member (a private Thread) reach only that member
                if ev.get("to") and ev["to"] != user.id:
                    continue
                await ws.send_text(json.dumps(ev, default=str))
            else:
                get.cancel()
                await ws.send_text('{"type":"ping"}')
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        reader.cancel()
        broker.unsubscribe(project_id, q)
        broker.publish(project_id, {"type": "presence", "user": hello["user"], "state": "offline"})
