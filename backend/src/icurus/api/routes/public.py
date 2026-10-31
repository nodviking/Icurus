"""Public data for the Methods, Status and Legal pages (PB-02, PB-04, PB-05). Generated from the same
configuration the engine uses, so the pages cannot drift from it (PB-02.b)."""

from __future__ import annotations

import asyncio
import time

import httpx
from fastapi import APIRouter
from sqlalchemy import text

from icurus.capabilities.registry import registry
from icurus.core.config import settings
from icurus.db.session import maker
from icurus.engine import tools as _tools  # noqa: F401
from icurus.engine.catalogue import COLLECTIONS
from icurus.engine.checks import THRESHOLDS
from icurus.engine.pipeline import REGISTRY
from icurus.engine.trust import CHECK_NAMES
from icurus.engine.version import ENGINE_VERSION
from icurus.findings.validity import GRADE_RULES as V_GRADES
from icurus.findings.validity import NAMES as V_NAMES

router = APIRouter(prefix="/public", tags=["public"])

CHECKS = {
    "CC-1": ("Could clouds or their shadows explain part of this?", "All optical Results", "Classes 3 (cloud shadow), 8 and 9 (cloud) and 10 (thin cirrus) of the Sentinel-2 classification layer, or the equivalent Landsat quality bits, are masked on both dates and widened by {dilation_px} pixels. The masked share of the Region is reported.", "Thin haze not classified as cloud; snow classified as cloud (CC-6 handles it)."),
    "CC-2": ("Could a change in sun angle on slopes explain part of this?", "Optical Results on sloped terrain", "From the Copernicus 30 m elevation model: slope S and aspect ψ. For each date, cos i = cos θz cos S + sin θz sin S cos(φs − ψ). On slopes over {slope_deg}°, a pixel is flagged if cos i < {low_cos_i} on either date or |Δcos i| ≥ {delta_cos_i}; anywhere, if a ray towards the sun meets the terrain (cast shadow).", "Errors in the elevation model in very steep valleys; vegetation height is not in the model."),
    "CC-3": ("Are the compared dates far apart in the growing season?", "Vegetation and water change", "The difference in day of year, measured on a circle (20 December and 10 January are 21 days apart).", "Agricultural cycles can still mimic change within the same season."),
    "CC-4": ("Were the inputs produced by different sensors or processing versions?", "Multi-date or multi-sensor Results", "Sensor, product level, collection and processing baseline are compared. The Sentinel-2 baseline 04.00 offset (January 2022) and Landsat Collection 2 scale and offset are applied automatically and recorded.", "Unknown processing changes cannot be detected."),
    "CC-5": ("Is enough of the Region covered by valid data?", "All Results", "The valid-pixel share of the Region after all masks, and the count of valid pixels.", "A large Region can pass with a small valid count in one part."),
    "CC-6": ("Could snow or ice on one date explain part of this?", "Optical Results", "Classification class 11, or NDSI = (Green − SWIR1) / (Green + SWIR1) above {ndsi}, on either date. The share of changed pixels that are snow is reported.", "Wet snow and debris-covered ice are under-detected."),
    "CC-7": ("Is a specialist model being used outside what it was trained on?", "Results using a specialist model", "The inputs are compared with the model's declared training domain: sensors, bands, resolution, landscapes and regions.", "A declared domain can itself be incomplete."),
    "CC-8": ("Do the parts add up exactly to the Region?", "All area Results", "Each pixel's geodesic area on the WGS84 ellipsoid; the parts (change, explained, opposite, stable, no valid data) must equal the Region in pixels exactly and in km² within floating-point tolerance. Boundary pixels count by their centre point.", "None expected; a failure is a software fault and caps the grade at D."),
}
STATUS_RULES = {
    "CC-1": "Pass under 5 %; Warning 5 to 25 %; Fail above 25 % of the Region.",
    "CC-2": "Not applicable if under 5 % of the Region is steeper than 10°. Pass under 5 % of changed pixels; Warning 5 to 40 %; Fail above 40 %.",
    "CC-3": "Pass under 30 days; Warning 30 to 60 days; Fail above 60 days.",
    "CC-4": "Pass if all inputs match or were harmonised by a known rule; Warning for documented cross-sensor comparisons; Fail otherwise.",
    "CC-5": "Pass at 90 % or more; Warning 50 to 90 %; Fail below 50 % or below 1 000 valid pixels.",
    "CC-6": "Pass under 2 %; Warning 2 to 15 %; Fail above 15 % of changed pixels.",
    "CC-7": "Pass inside the declared domain; Warning partly outside; Fail if sensors or bands do not match.",
    "CC-8": "Pass or Fail only. Fail caps the grade at D.",
}
GRADES = [
    ("A", "High confidence", "All applicable checks pass; coverage at least 90 %; explained by checks under 5 %."),
    ("B", "Usable with caveats", "No check fails; at most two warn; coverage at least 75 %; explained by checks under 25 %."),
    ("C", "Indicative only", "Not A or B, and at most one check fails or could not run; coverage at least 50 %. A check that could not run caps the grade at C."),
    ("D", "Not reliable", "Two or more checks fail, or coverage under 50 %, or area integrity (CC-8) fails."),
]


@router.get("/methods")
async def methods():
    checks = []
    for cid, (asks, applies, how, limits) in CHECKS.items():
        t = THRESHOLDS.get(cid, {})
        checks.append({"id": cid, "name": CHECK_NAMES[cid], "asks": asks, "applies": applies, "how": how.format(**t) if t else how, "statuses": STATUS_RULES[cid], "limits": limits, "thresholds": t})
    # the land engine's Tools stay as their own section ("Land engine steps"); the capability
    # registry is what selection uses (ICU-BE-003 p. 57 API-130)
    tools = [t.describe() for t in REGISTRY.values()]
    caps = [{"id": d.id, "title": d.title, "summary": d.summary, "kind": d.kind, "operation": d.operation, "status": d.status, "licence": d.licence, "provenance_tag": d.provenance_tag} for d in registry()]
    data = [{"id": c.id, "title": c.title, "provider": c.provider, "resolution_m": c.resolution_m, "licence": c.licence, "attribution": c.attribution, "bands": c.bands, "kind": c.kind} for c in COLLECTIONS.values()]
    return {"engine": ENGINE_VERSION, "checks": checks, "grades": [{"grade": g, "meaning": m, "rule": r} for g, m, r in GRADES], "capabilities": caps, "validity_checks": [{"id": k, "name": n, "examples": e} for k, (n, e) in V_NAMES.items()], "answer_grades": [{"grade": g, "meaning": m, "rule": r} for g, m, r in V_GRADES], "tools": tools, "data": data, "model": {"name": settings().llm_model, "provider": "Groq"}}


_status_cache: dict = {"t": 0, "v": None}


async def _ping(url: str, headers: dict | None = None) -> tuple[str, float | None]:
    t0 = time.time()
    try:
        async with httpx.AsyncClient(timeout=6) as c:
            r = await c.get(url, headers=headers)
        ok = r.status_code < 500 and r.status_code != 429
        return ("working" if ok else "degraded"), round(time.time() - t0, 2)
    except httpx.HTTPError:
        return "unavailable", None


WORKER_STATE = {"online": "working", "busy": "working", "degraded": "degraded", "offline": "unavailable", "not_configured": "unavailable"}
PROVIDERS = {"data.swpc": "NOAA Space Weather Prediction Center", "data.usgs": "USGS earthquake catalogue", "data.fdsn": "FDSN seismic stations", "data.openmeteo": "Open-Meteo weather", "data.gml": "NOAA GML CO2", "data.gistemp": "NASA GISTEMP", "data.cpc": "NOAA CPC ENSO index"}


async def _worker_rows() -> list[dict]:
    """One row per Kaggle model worker (API-131), from the workers table; checked on demand."""
    from sqlalchemy import select

    from icurus.db.models import Worker

    rows = []
    async with maker()() as db:
        by_id = {w.id: w for w in (await db.scalars(select(Worker))).all()}
    for wid in ("terra", "helios", "cosmos"):
        w = by_id.get(wid)
        state = w.state if w else "not_configured"
        if not settings().worker_urls().get(wid):
            state = "not_configured"
        note = {"not_configured": "not configured", "offline": "offline: the models it runs fall back or are unavailable"}.get(state)
        if note is None and w and w.last_health:
            gpus = w.last_health.get("gpus") or []
            note = f"{state}; {len(gpus)} GPU{'s' if len(gpus) != 1 else ''}" if gpus else state
        rows.append({"id": f"worker.{wid}", "name": f"Model worker {wid.title()}", "state": WORKER_STATE[state], "note": note})
    return rows


async def _provider_rows() -> list[dict]:
    """One row per data provider: when the connector last fetched successfully."""
    from sqlalchemy import func, select

    from icurus.db.models import DataCache

    async with maker()() as db:
        last = {}
        for prefix in PROVIDERS:
            last[prefix] = await db.scalar(select(func.max(DataCache.expires_at)).where(DataCache.source.like(prefix + ".%")))
    return [{"id": prefix, "name": name, "state": "working" if last[prefix] else "degraded", "note": "fetched recently" if last[prefix] else "not used yet"} for prefix, name in PROVIDERS.items()]


async def _llm_row() -> dict:
    from icurus.llm.gateway import scheduler

    s = settings()
    snap = await scheduler().snapshot(s.active_llm_model)
    used, limit = snap["day"]["tokens_used"], snap["day"]["tokens_limit"]
    key = s.active_llm_api_key
    state = "working" if key and used < 0.9 * limit else "degraded" if key else "unavailable"
    prov_name = "OpenAI" if s.is_openai else "Groq"
    return {"id": "llm.budget", "name": f"Language model ({prov_name}) budget today", "state": state, "note": f"{used:,} of {limit:,} tokens used" + ("" if snap["deep_available"] else "; Deep Research paused")}


@router.get("/status")
async def status():
    """Each dependency that can make a Result fail or degrade, including the AI service (PB-04)."""
    if time.time() - _status_cache["t"] < 60 and _status_cache["v"]:
        return _status_cache["v"]
    db_state = "working"
    try:
        async with maker()() as db:
            await db.execute(text("select 1"))
    except Exception:  # noqa: BLE001
        db_state = "unavailable"
    s = settings()
    llm_ping_url = "https://api.openai.com/v1/models" if s.is_openai else "https://api.groq.com/openai/v1/models"
    (stac, stac_t), (llm, llm_t) = await asyncio.gather(
        _ping("https://planetarycomputer.microsoft.com/api/stac/v1/collections/sentinel-2-l2a"),
        _ping(llm_ping_url, {"Authorization": f"Bearer {s.active_llm_api_key}"}) if s.active_llm_api_key else asyncio.sleep(0, ("unavailable", None)),
    )
    services = [
        {"id": "app", "name": "Workspace and sign-in", "state": "working" if db_state == "working" else "unavailable", "note": None},
        {"id": "catalogue", "name": "Satellite catalogue (Planetary Computer)", "state": stac, "note": f"answered in {stac_t} s" if stac_t else "not answering"},
        {"id": "planning", "name": "AI planning and answers", "state": llm, "note": f"answered in {llm_t} s" if llm_t else "not answering"},
        {"id": "compute", "name": "Runs and checks", "state": "working" if db_state == "working" else "unavailable", "note": f"engine {ENGINE_VERSION}"},
    ]
    services += await _worker_rows() + await _provider_rows() + [await _llm_row()]
    order = {"working": 0, "degraded": 1, "unavailable": 2}
    core = [s for s in services if not s["id"].startswith(("worker.", "data.", "llm."))]
    worst = max(core, key=lambda s: order[s["state"]])
    summary = "All core services are working" if worst["state"] == "working" else f"{worst['name']} {'is degraded' if worst['state'] == 'degraded' else 'is unavailable'}"
    v = {"summary": summary, "worst": worst["state"], "services": services, "checked_at": time.time(), "notes": []}
    _status_cache.update(t=time.time(), v=v)
    return v


@router.get("/demo")
async def demo_snapshot():
    """The curated public Snapshot behind "See a real Result" on the landing page (PB-01.a):
    a Snapshot of the real demo vegetation Result, created once."""
    from sqlalchemy import select

    from icurus.api.routes.share import freeze_result, render_preview
    from icurus.core.ids import token
    from icurus.db.models import KeyValue, Project, Result, Snapshot

    async with maker()() as db:
        kv = await db.get(KeyValue, "demo_snapshot")
        if kv:
            s = await db.scalar(select(Snapshot).where(Snapshot.token == kv.value.get("token"), Snapshot.revoked_at.is_(None)))
            if s:
                return {"token": s.token, "title": s.title, "values": {k: s.frozen["values"].get(k) for k in ("after_checks_km2", "before_checks_km2", "no_valid_data_km2", "explained_by_check_km2")}, "grade": s.frozen.get("grade"), "reasons": s.frozen.get("reasons")}
        tpl = await db.get(KeyValue, "demo_template")
        if not tpl:
            return {"token": None}
        p = await db.get(Project, tpl.value["project_id"])
        r = await db.scalar(select(Result).where(Result.project_id == p.id, Result.status == "complete", Result.theme == "vegetation"))
        if not r:
            return {"token": None}
        owner = p.memberships[0].user_id if p.memberships else None
        snap = Snapshot(token=token(24), project_id=p.id, kind="result", result_id=r.id, title=f"{r.title}, Joshimath", frozen=await freeze_result(db, p, r), created_by=owner or "system")
        db.add(snap)
        await db.flush()
        snap.preview_key = await asyncio.to_thread(render_preview, r, p.id, snap.id)
        if kv:
            kv.value = {"token": snap.token}
        else:
            db.add(KeyValue(key="demo_snapshot", value={"token": snap.token}))
        await db.commit()
        return {"token": snap.token, "title": snap.title, "values": {k: r.values.get(k) for k in ("after_checks_km2", "before_checks_km2", "no_valid_data_km2", "explained_by_check_km2")}, "grade": r.grade, "reasons": r.reasons}
