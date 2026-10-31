"""The Catalogue (WS-08) and STAC connections (WS-16.c): collections with licences (R-19), scene
search with cloud measured over the Region, previews read from the remote COGs, Add as Layer."""

from __future__ import annotations

import asyncio
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from functools import lru_cache

import numpy as np
from fastapi import APIRouter, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from icurus.api.deps import AsEditor, AsOwner, AsViewer, CurrentUser, Db
from icurus.core.audit import audit
from icurus.core.errors import ApiError, not_found
from icurus.core.secrets import encrypt
from icurus.core.storage import store
from icurus.core.tiles import sign, verify
from icurus.db.models import Layer, Region, StacConnection
from icurus.engine import catalogue as cat
from icurus.engine.geo import Grid, bbox

router = APIRouter(tags=["catalogue"])
log = logging.getLogger("icurus.catalogue")
DETAILS = {
    "sentinel-2-l2a": ("Optical", "every 5 days", "2015 to now"),
    "landsat-c2-l2": ("Optical", "every 8 days", "2013 to now"),
    "sentinel-1-rtc": ("Radar", "every 6 to 12 days · sees through cloud", "2014 to now"),
    "cop-dem-glo-30": ("Elevation", "static", "2011 to 2015 survey"),
    "jrc-gsw": ("Water", "water occurrence", "1984 to 2021"),
    "esa-worldcover": ("Land cover", "annual", "2020, 2021"),
}


@router.get("/projects/{project_id}/catalogue")
async def collections(pm: AsViewer, db: Db):
    p, _ = pm
    pub = [{"id": c.id, "title": c.title, "provider": c.provider, "kind": DETAILS[c.id][0], "resolution_m": c.resolution_m, "revisit": DETAILS[c.id][1], "span": DETAILS[c.id][2], "licence": c.licence, "attribution": c.attribution, "bands": c.bands, "access": "Microsoft Planetary Computer", "searchable": c.kind in ("optical", "sar")} for c in cat.COLLECTIONS.values()]
    conns = (await db.scalars(select(StacConnection).where(StacConnection.project_id == p.id))).all()
    yours = [{"id": f"conn:{k.id}:{c}", "title": c, "provider": k.name, "kind": "Your catalogues", "connection": k.id, "read_only": True} for k in conns for c in k.collections]
    return {"public": pub, "yours": yours}


@lru_cache(maxsize=512)
def _item(collection: str, item_id: str, hour: int) -> dict:
    import planetary_computer
    import pystac_client

    c = pystac_client.Client.open(cat.STAC_URL)
    it = c.get_collection(collection).get_item(item_id)
    if not it:
        raise ApiError(404, "not_found", "That scene does not exist.")
    return planetary_computer.sign(it).to_dict()


def item(collection: str, item_id: str) -> dict:
    return _item(collection, item_id, int(time.time() // 1800))


class SceneQuery(BaseModel):
    collection: str = "sentinel-2-l2a"
    region_id: str
    window: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}/\d{4}-\d{2}-\d{2}$")
    max_cloud: float = Field(20, ge=0, le=100)
    sort: str = Field("clearest", pattern="^(clearest|newest)$")


def _scenes(q: SceneQuery, geom: dict) -> list[dict]:
    """Cloud over the Region, not the whole scene (WS-08.b), measured on the classification layer
    at 120 m for the most promising dates."""
    items = cat.search(q.collection, bbox(geom), q.window, None)
    days = cat.group_by_day(items)
    g = Grid.for_region(geom, 120)
    mask = g.region_mask(geom)
    coll = cat.COLLECTIONS[q.collection]
    ranked = sorted(days, key=lambda d: np.mean([i["properties"].get("eo:cloud_cover", 0) or 0 for i in days[d]]))[:10]

    def measure(d: str) -> dict:
        its = days[d]
        s = cat.item_summary(its[0])
        cloud = cover = None
        if "scl" in coll.bands:
            try:
                scl = cat.load(its, g, [coll.bands["scl"]], resampling="nearest")[coll.bands["scl"]]
                inside = np.isfinite(scl) & (scl > 0) & mask
                cover = float(inside.sum() / max(mask.sum(), 1))
                cloud = float((np.isin(scl, [3, 8, 9, 10]) & inside).sum() / max(inside.sum(), 1))
            except Exception as e:  # noqa: BLE001 - a scene that cannot be measured is listed without the measure
                log.info("could not measure cloud over the Region for %s: %s", d, e)
        return {**s, "date": d, "items": [i["id"] for i in its], "cloud_region": cloud, "coverage": cover, "item": its[0]["id"]}

    # the dates are measured in parallel: each is a small read over the network
    with ThreadPoolExecutor(max_workers=5) as pool:
        out = list(pool.map(measure, ranked))
    out = [x for x in out if x["cloud_region"] is None or x["cloud_region"] * 100 <= q.max_cloud]
    out.sort(key=(lambda x: (x["cloud_region"] if x["cloud_region"] is not None else 1, -(x["coverage"] or 0))) if q.sort == "clearest" else (lambda x: x["date"]), reverse=q.sort == "newest")
    return out


@router.post("/projects/{project_id}/catalogue/scenes")
async def scenes(body: SceneQuery, pm: AsViewer, db: Db):
    p, _ = pm
    r = await db.get(Region, body.region_id)
    if not r or r.project_id != p.id:
        raise not_found("This Region")
    if body.collection not in cat.COLLECTIONS or cat.COLLECTIONS[body.collection].kind not in ("optical", "sar"):
        raise ApiError(422, "invalid", "Scenes can be searched in optical and radar collections.")
    rows = await asyncio.to_thread(_scenes, body, r.geometry)
    for x in rows:
        key = f"{body.collection}/{x['item']}"
        x["preview"] = {m: f"/projects/{p.id}/catalogue/tiles/{key}/{{z}}/{{x}}/{{y}}.png?mode={m}&sig={sign(key + m)}" for m in ("true", "false", "cloud")}
    note = None
    if not rows:
        note = f"No {cat.COLLECTIONS[body.collection].title} scene in {body.window.replace('/', ' to ')} has less than {body.max_cloud:.0f} % cloud over this Region."
    return {"scenes": rows, "note": note}


MODES = {"true": ("B04", "B03", "B02"), "false": ("B08", "B04", "B03")}


# reading remote COGs: no directory listings, cached headers and blocks, merged range requests
GDAL_ENV = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif,.TIF,.tiff",
    "VSI_CACHE": "TRUE",
    "VSI_CACHE_SIZE": 50000000,
    "GDAL_HTTP_MERGE_CONSECUTIVE_RANGES": "YES",
    "GDAL_HTTP_MULTIPLEX": "YES",
    "GDAL_CACHEMAX": 200,
}
_pool = ThreadPoolExecutor(max_workers=8)


def _tile(href: str, z: int, x: int, y: int, resampling: str):
    import rasterio
    from rio_tiler.io import Reader

    with rasterio.Env(**GDAL_ENV), Reader(href) as src:
        return src.tile(x, y, z, resampling_method=resampling)


def _render_scene(collection: str, item_id: str, mode: str, z: int, x: int, y: int) -> bytes | None:
    from rio_tiler.errors import TileOutsideBounds
    from rio_tiler.models import ImageData

    it = item(collection, item_id)
    a = it["assets"]
    try:
        if mode == "cloud":
            img = _tile(a["SCL"]["href"], z, x, y, "nearest")
            cm = {3: (40, 40, 40, 200), 8: (220, 220, 220, 210), 9: (255, 255, 255, 230), 10: (180, 210, 255, 200), 11: (120, 220, 255, 220)}
            return img.render(img_format="PNG", colormap={k: cm.get(k, (0, 0, 0, 0)) for k in range(256)})
        ims = list(_pool.map(lambda b: _tile(a[b]["href"], z, x, y, "bilinear"), MODES[mode]))
        bands = [im.data[0].astype("float32") for im in ims]
        valid = np.logical_and.reduce([im.mask > 0 for im in ims])
        offset = 1000.0 if float(it["properties"].get("s2:processing_baseline", "0") or 0) >= 4.0 else 0.0
        rgb = (np.clip((np.stack(bands) - offset) / 2500.0, 0, 1) ** (1 / 1.6) * 254 + 1).astype("uint8")
        return ImageData(np.ma.MaskedArray(rgb, mask=np.broadcast_to(~valid, rgb.shape))).render(img_format="PNG")
    except TileOutsideBounds:
        return None


@router.get("/projects/{project_id}/catalogue/tiles/{collection}/{item_id}/{z}/{x}/{y}.png")
async def scene_tile(project_id: str, collection: str, item_id: str, z: int, x: int, y: int, mode: str, sig: str):
    from icurus.api.routes.tiles import EMPTY

    if mode not in ("true", "false", "cloud") or not verify(f"{collection}/{item_id}{mode}", sig):
        raise ApiError(403, "no_access", "This tile link is not valid.")
    # a scene never changes, so rendered tiles are kept in the object store and served from there
    key = f"cache/scenes/{collection}/{item_id}/{mode}/{z}/{x}/{y}.png"
    st = store()
    if await asyncio.to_thread(st.exists, key):
        return Response(await asyncio.to_thread(st.get_bytes, key) or EMPTY, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})
    try:
        png = await asyncio.to_thread(_render_scene, collection, item_id, mode, z, x, y)
        await asyncio.to_thread(st.put_bytes, key, png or b"")
    except Exception as e:
        raise ApiError(503, "provider_busy", "The catalogue is busy. Try again in a few seconds.", {"retry_after": 8}) from e
    return Response(png or EMPTY, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


class AddLayer(BaseModel):
    collection: str
    item_id: str
    date: str
    mode: str = Field("true", pattern="^(true|false|cloud)$")


@router.post("/projects/{project_id}/catalogue/layers", status_code=201)
async def add_layer(body: AddLayer, pm: AsEditor, db: Db):
    p, _ = pm
    n = (await db.scalar(select(func.max(Layer.order)).where(Layer.project_id == p.id))) or 0
    label = {"true": "True colour", "false": "False colour", "cloud": "Cloud mask"}[body.mode]
    lay = Layer(project_id=p.id, name=f"{label}, {body.date} · {cat.COLLECTIONS[body.collection].title}", kind="catalogue", source=f"stac:{body.collection}/{body.item_id}", style={"type": "scene", "mode": body.mode}, time=body.date, order=n + 1)
    db.add(lay)
    await db.commit()
    return {"id": lay.id}


def scene_layer_url(project_id: str, source: str, mode: str) -> str:
    key = source.split(":", 1)[1]
    return f"/projects/{project_id}/catalogue/tiles/{key}/{{z}}/{{x}}/{{y}}.png?mode={mode}&sig={sign(key + mode)}"


# ---------- connections (WS-16.c) ----------


class ConnectionIn(BaseModel):
    url: str = Field(pattern=r"^https://", max_length=500)
    key: str | None = Field(None, max_length=500)
    name: str | None = Field(None, max_length=160)
    collections: list[str] | None = None


def _test(url: str, key: str | None) -> list[dict]:
    import pystac_client

    headers = {"Authorization": f"Bearer {key}"} if key else None
    c = pystac_client.Client.open(url, headers=headers, timeout=15)
    return [{"id": x.id, "title": x.title or x.id} for x in c.get_collections()][:100]


@router.post("/projects/{project_id}/connections/test")
async def test_connection(body: ConnectionIn, pm: AsOwner):
    try:
        cols = await asyncio.to_thread(_test, body.url, body.key)
    except Exception as e:
        raise ApiError(422, "connection_failed", f"The catalogue did not answer as a STAC API ({str(e)[:120]}).") from e
    return {"collections": cols}


@router.get("/projects/{project_id}/connections")
async def list_connections(pm: AsViewer, db: Db):
    p, _ = pm
    rows = (await db.scalars(select(StacConnection).where(StacConnection.project_id == p.id))).all()
    return [{"id": k.id, "name": k.name, "url": k.url, "key_stored": bool(k.key_encrypted), "collections": k.collections, "tested_at": k.tested_at} for k in rows]


@router.post("/projects/{project_id}/connections", status_code=201)
async def add_connection(body: ConnectionIn, pm: AsOwner, user: CurrentUser, db: Db):
    p, _ = pm
    try:
        cols = await asyncio.to_thread(_test, body.url, body.key)
    except Exception as e:
        raise ApiError(422, "connection_failed", f"The catalogue did not answer as a STAC API ({str(e)[:120]}).") from e
    chosen = body.collections or [c["id"] for c in cols]
    k = StacConnection(project_id=p.id, name=body.name or body.url.split("//")[1].split("/")[0], url=body.url, key_encrypted=encrypt(body.key) if body.key else None, collections=chosen, tested_at=datetime.now(UTC), created_by=user.id)
    db.add(k)
    audit(db, "connection.added", actor=user.id, project=p.id, target=body.url)
    await db.commit()
    return {"id": k.id, "name": k.name, "url": k.url, "key_stored": bool(k.key_encrypted), "collections": k.collections, "tested_at": k.tested_at}


@router.delete("/projects/{project_id}/connections/{kid}", status_code=204)
async def remove_connection(kid: str, pm: AsOwner, user: CurrentUser, db: Db):
    p, _ = pm
    k = await db.get(StacConnection, kid)
    if not k or k.project_id != p.id:
        raise not_found("This connection")
    await db.delete(k)
    audit(db, "connection.removed", actor=user.id, project=p.id, target=k.url)
    await db.commit()
