"""Data (WS-09): GeoTIFF and COG upload (D-6), inspection, versions and band mapping. Datasets are
visible only inside their Project (R-14); embedded content is never executed."""

from __future__ import annotations

import asyncio
import os
import tempfile
from datetime import UTC, datetime

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import Text, cast, func, select

from icurus.api.deps import AsEditor, AsViewer, CurrentUser, Db
from icurus.api.routes.science import layer_url
from icurus.core.audit import audit
from icurus.core.errors import ApiError, not_found
from icurus.core.events import broker
from icurus.core.storage import store
from icurus.db.models import Dataset, DatasetVersion, Layer, Result
from icurus.db.session import maker

router = APIRouter(tags=["data"])
MAX_BYTES = 2 * 1024**3  # 2 GB per file (OQ-8 may change it)
STANDARD = ["blue", "green", "red", "nir", "swir1", "swir2", "red_edge", "pan", "other"]
ENABLES = {"NDVI": {"nir", "red"}, "EVI": {"nir", "red", "blue"}, "NDWI": {"green", "nir"}, "MNDWI": {"green", "swir1"}, "NDBI": {"swir1", "nir"}, "NBR": {"nir", "swir2"}}


def version_out(v: DatasetVersion) -> dict:
    mapped = {b.get("standard") for b in v.bands if b.get("standard")}
    return {
        "id": v.id,
        "version": v.version,
        "status": v.status,
        "size_bytes": v.size_bytes,
        "meta": v.meta,
        "bands": v.bands,
        "missing": v.missing,
        "error": v.error,
        "created_at": v.created_at,
        "created_by": v.created_by,
        "enables": [k for k, need in ENABLES.items() if need <= mapped],
        "url": layer_url(v.object_key.split("/")[1], v.object_key) if v.object_key and v.status == "ready" else None,
    }


async def dataset_out(db: Db, d: Dataset) -> dict:
    vs = (await db.scalars(select(DatasetVersion).where(DatasetVersion.dataset_id == d.id).order_by(DatasetVersion.version.desc()))).all()
    return {"id": d.id, "name": d.name, "created_at": d.created_at, "versions": [version_out(v) for v in vs], "current": version_out(vs[0]) if vs else None}


@router.get("/projects/{project_id}/datasets")
async def list_datasets(pm: AsViewer, db: Db):
    p, _ = pm
    rows = (await db.scalars(select(Dataset).where(Dataset.project_id == p.id, Dataset.deleted_at.is_(None)).order_by(Dataset.created_at.desc()))).all()
    return [await dataset_out(db, d) for d in rows]


@router.post("/projects/{project_id}/datasets/upload", status_code=201)
async def upload(request: Request, pm: AsEditor, user: CurrentUser, db: Db, name: str):
    """The file streams in the request body. Re-uploading a file with the same name creates a new
    version (ICU-VIS-001 §14.2)."""
    p, _ = pm
    name = os.path.basename(name)[:200]
    if not name.lower().endswith((".tif", ".tiff")):
        raise ApiError(422, "upload_not_accepted", "Upload a GeoTIFF or Cloud-Optimised GeoTIFF (.tif).")
    d = await db.scalar(select(Dataset).where(Dataset.project_id == p.id, Dataset.name == name, Dataset.deleted_at.is_(None)))
    if not d:
        d = Dataset(project_id=p.id, name=name, created_by=user.id)
        db.add(d)
        await db.flush()
    n = (await db.scalar(select(func.max(DatasetVersion.version)).where(DatasetVersion.dataset_id == d.id)) or 0) + 1
    v = DatasetVersion(id=f"{d.id}.v{n}", dataset_id=d.id, version=n, status="uploading", created_by=user.id)
    db.add(v)
    await db.commit()
    fd, tmp = tempfile.mkstemp(suffix=".tif")
    size = 0
    try:
        with os.fdopen(fd, "wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_BYTES:
                    raise ApiError(413, "upload_too_large", "The file is larger than 2 GB.")
                f.write(chunk)
    except ApiError:
        os.unlink(tmp)
        v.status, v.error = "rejected", "The file is larger than 2 GB."
        await db.commit()
        raise
    v.size_bytes, v.status = size, "reading"
    await db.commit()
    broker.publish(p.id, {"type": "data_changed"})
    asyncio.create_task(_inspect(p.id, v.id, tmp))
    audit(db, "dataset.uploaded", actor=user.id, project=p.id, target=v.id, bytes=size)
    await db.commit()
    return await dataset_out(db, d)


def _read_and_convert(path: str, key: str) -> dict:
    import rasterio
    import rasterio.warp
    from rasterio.shutil import copy as rio_copy

    from icurus.engine.geo import geodesic_area_km2

    with rasterio.open(path) as src:
        if not src.crs:
            return {"error": "This file has no coordinate system, so ICURUS cannot place it on Earth."}
        b = rasterio.warp.transform_bounds(src.crs, "EPSG:4326", *src.bounds)
        poly = {"type": "Polygon", "coordinates": [[[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]], [b[0], b[1]]]]}
        tags = src.tags()
        meta = {
            "crs": src.crs.to_string(),
            "crs_name": src.crs.to_wkt().split('"')[1] if '"' in src.crs.to_wkt() else src.crs.to_string(),
            "resolution_m": abs(src.res[0]) if src.crs.is_projected else None,
            "resolution": list(src.res),
            "width": src.width,
            "height": src.height,
            "count": src.count,
            "dtype": src.dtypes[0],
            "nodata": src.nodata,
            "bounds": list(b),
            "area_km2": geodesic_area_km2(poly),
            "acquired": (tags.get("TIFFTAG_DATETIME") or tags.get("ACQUISITION_DATE") or "").replace(":", "-", 2)[:10] or None,
            "licence": tags.get("LICENCE") or tags.get("LICENSE"),
            "descriptions": list(src.descriptions),
        }
        is_cog = src.profile.get("tiled") and bool(src.overviews(1))
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "cog.tif")
        if is_cog:
            out = path
        else:
            rio_copy(path, out, driver="COG", compress="deflate", overview_resampling="average")
        with open(out, "rb") as f:
            store().put_bytes(key, f.read())
    meta["converted_to_cog"] = not is_cog
    return {"meta": meta}


async def _inspect(project_id: str, vid: str, path: str) -> None:
    try:
        key = f"projects/{project_id}/datasets/{vid}.tif"
        out = await asyncio.to_thread(_read_and_convert, path, key)
    except Exception as e:  # noqa: BLE001 - an unreadable file is "not accepted", with the reason
        out = {"error": f"The file could not be read as a GeoTIFF ({str(e)[:160]})."}
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
    async with maker()() as db:
        v = await db.get(DatasetVersion, vid)
        if "error" in out:
            v.status, v.error = "rejected", out["error"]
        else:
            m = out["meta"]
            v.meta, v.object_key = m, key
            v.bands = [{"index": i + 1, "name": (m["descriptions"][i] or f"Band {i + 1}"), "standard": _guess(m["descriptions"][i])} for i in range(m["count"])]
            # missing fields are asked for, not guessed (ICU-VIS-001 §14.2)
            v.missing = [f for f, ok in (("acquisition date", m.get("acquired")), ("licence", m.get("licence"))) if not ok]
            v.status = "needs_details" if v.missing else "ready"
        await db.commit()
    broker.publish(project_id, {"type": "data_changed"})


def _guess(desc: str | None) -> str | None:
    """Only explicit band descriptions are mapped; anything else waits for the user."""
    d = (desc or "").strip().lower()
    return d if d in STANDARD else None


class DetailsIn(BaseModel):
    acquired: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    licence: str | None = Field(None, max_length=200)
    bands: list[dict] | None = None  # [{index, standard}]


@router.patch("/projects/{project_id}/datasets/{did}/versions/{vid}")
async def add_details(did: str, vid: str, body: DetailsIn, pm: AsEditor, db: Db):
    p, _ = pm
    v = await db.get(DatasetVersion, vid)
    d = await db.get(Dataset, did)
    if not v or not d or d.project_id != p.id or v.dataset_id != d.id:
        raise not_found("This Dataset")
    m = dict(v.meta)
    if body.acquired:
        m["acquired"] = body.acquired
    if body.licence:
        m["licence"] = body.licence
    v.meta = m
    if body.bands is not None:
        by = {b["index"]: b.get("standard") for b in body.bands}
        v.bands = [{**b, "standard": by.get(b["index"], b.get("standard")) if by.get(b["index"]) in STANDARD or by.get(b["index"]) is None else b.get("standard")} for b in v.bands]
    v.missing = [f for f, ok in (("acquisition date", m.get("acquired")), ("licence", m.get("licence"))) if not ok]
    if v.status in ("needs_details", "ready") and v.object_key:
        v.status = "needs_details" if v.missing else "ready"
    await db.commit()
    broker.publish(p.id, {"type": "data_changed"})
    return version_out(v)


@router.post("/projects/{project_id}/datasets/{did}/layer", status_code=201)
async def add_layer(did: str, pm: AsEditor, db: Db):
    """Add to stage: the current ready version as a Layer."""
    p, _ = pm
    d = await db.get(Dataset, did)
    if not d or d.project_id != p.id:
        raise not_found("This Dataset")
    v = await db.scalar(select(DatasetVersion).where(DatasetVersion.dataset_id == d.id, DatasetVersion.status == "ready").order_by(DatasetVersion.version.desc()))
    if not v:
        raise ApiError(409, "not_ready", "The Dataset is not ready yet.")
    rgb = {b["standard"]: b["index"] for b in v.bands if b.get("standard")}
    style = {"type": "rgb"} if v.meta.get("count", 1) >= 3 and v.meta.get("dtype") == "uint8" else {"type": "diverging", "range": [0, 1], "colormap": "viridis", "bands": [rgb.get("red", 1)]}
    n = (await db.scalar(select(func.max(Layer.order)).where(Layer.project_id == p.id))) or 0
    lay = Layer(project_id=p.id, name=f"{d.name} · Dataset v{v.version}", kind="dataset", source=f"dataset:{v.id}", object_key=v.object_key, style=style, time=v.meta.get("acquired"), order=n + 1)
    db.add(lay)
    await db.commit()
    return {"id": lay.id}


@router.delete("/projects/{project_id}/datasets/{did}", status_code=204)
async def delete_dataset(did: str, pm: AsEditor, user: CurrentUser, db: Db):
    """Blocked while a version is used by a Result (WS-09.d)."""
    p, _ = pm
    d = await db.get(Dataset, did)
    if not d or d.project_id != p.id:
        raise not_found("This Dataset")
    used = await db.scalar(select(func.count()).select_from(Result).where(Result.project_id == p.id, cast(Result.evidence, Text).like(f"%dataset:{d.id}.v%")))
    if used:
        raise ApiError(409, "in_use", "A version of this Dataset is used by a Result, so it cannot be deleted.")
    d.deleted_at = datetime.now(UTC)
    audit(db, "dataset.deleted", actor=user.id, project=p.id, target=d.id)
    await db.commit()
    broker.publish(p.id, {"type": "data_changed"})
