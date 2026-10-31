"""Target chip search across places, sky objects, stations, solar regions and lunar features
(ICU-BE-003 p. 57 Table 35)."""

from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter

from icurus.api.deps import CurrentUser
from icurus.understand import resolve as R
from icurus.understand.schema import Target

router = APIRouter(tags=["targets"])
log = logging.getLogger("icurus.targets")
FRAMES = ("earth_geographic", "sky_icrs", "heliographic", "selenographic", "station")


@router.get("/targets/resolve")
async def resolve_targets(q: str, user: CurrentUser, frame: Literal["earth_geographic", "sky_icrs", "heliographic", "selenographic", "station"] | None = None):
    if len(q.strip()) < 2:
        return []
    from icurus.api.routes.regions import find_places

    out = []
    for f in [frame] if frame else FRAMES:
        try:
            r = await R.resolve(Target(text=q, frame=f, role="subject"), places=find_places)
        except Exception:
            log.info("target search in %s failed", f, exc_info=True)
            continue
        if isinstance(r, R.Resolved):
            out.append({"frame": f, "name": r.name, "text": q, "source": r.source, "geometry": r.geometry, "coordinates": r.coordinates})
        elif isinstance(r, R.Clarify):
            out += [{"frame": f, "name": o["label"], "text": o["name"], "source": "gazetteer", "geometry": o.get("geometry"), "coordinates": None} for o in r.options]
    return out
