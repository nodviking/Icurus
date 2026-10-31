"""Regions (WS-06): drawn, uploaded, found by place name, or buffered. Areas are geodesic (CC-8)."""

from __future__ import annotations

import asyncio
import json
import tempfile
import time
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import APIRouter, File, UploadFile
from pydantic import BaseModel, Field
from shapely.geometry import mapping, shape
from shapely.ops import unary_union
from shapely.validation import explain_validity, make_valid
from sqlalchemy import select

from icurus.api.deps import AsEditor, AsViewer, CurrentUser, Db
from icurus.core.audit import audit
from icurus.core.config import settings
from icurus.core.errors import ApiError, not_found
from icurus.db.models import Region, Result
from icurus.engine.geo import bbox, buffer_km, geodesic_area_km2

router = APIRouter(tags=["regions"])
MAX_UPLOAD = 20 * 1024 * 1024


def region_out(r: Region, used_by: list[str] | None = None) -> dict:
    limit = settings().max_region_km2
    return {
        "id": r.id,
        "name": r.name,
        "geometry": r.geometry,
        "bbox": r.bbox,
        "area_km2": r.area_km2,
        "source": r.source,
        "source_detail": r.source_detail,
        "parent_id": r.parent_id,
        "created_at": r.created_at,
        "used_by": used_by or [],
        "over_limit": r.area_km2 > limit,
        "limit_km2": limit,
    }


def clean_geometry(geom: dict) -> dict:
    """Polygons only, valid, in WGS84 longitude/latitude."""
    try:
        g = shape(geom)
    except Exception as e:
        raise ApiError(422, "invalid_geometry", "This shape is not a valid polygon.") from e
    if g.geom_type not in ("Polygon", "MultiPolygon"):
        raise ApiError(422, "invalid_geometry", "A Region must be an area (polygon), not a point or a line.")
    if not g.is_valid:
        fixed = make_valid(g)
        polys = [p for p in getattr(fixed, "geoms", [fixed]) if p.geom_type in ("Polygon", "MultiPolygon")]
        if not polys:
            raise ApiError(422, "invalid_geometry", f"This shape is not valid ({explain_validity(g)}).")
        g = unary_union(polys)
    minx, miny, maxx, maxy = g.bounds
    if minx < -180 or maxx > 180 or miny < -90 or maxy > 90:
        raise ApiError(422, "invalid_geometry", "The coordinates are not longitude and latitude (WGS84).")
    if g.area == 0:
        raise ApiError(422, "invalid_geometry", "This shape has no area.")
    return mapping(g)


async def _used_by(db: Db, project_id: str) -> dict[str, list[str]]:
    rows = (await db.execute(select(Result.region_id, Result.title, Result.version).where(Result.project_id == project_id, Result.status == "complete"))).all()
    out: dict[str, list[str]] = {}
    for rid, title, v in rows:
        out.setdefault(rid, []).append(f"{title}, v{v}")
    return out


@router.get("/projects/{project_id}/regions")
async def list_regions(pm: AsViewer, db: Db):
    p, _ = pm
    rows = (await db.scalars(select(Region).where(Region.project_id == p.id, Region.deleted_at.is_(None)).order_by(Region.created_at.desc()))).all()
    used = await _used_by(db, p.id)
    return [region_out(r, used.get(r.id)) for r in rows]


class RegionIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    geometry: dict
    source: str = Field("drawn", pattern="^(drawn|uploaded|place)$")
    source_detail: str = Field("", max_length=300)


async def _create(db: Db, project_id: str, user_id: str, name: str, geom: dict, source: str, detail: str = "", parent: str | None = None) -> Region:
    geom = clean_geometry(geom)
    r = Region(project_id=project_id, name=name.strip(), geometry=geom, bbox=list(bbox(geom)), area_km2=geodesic_area_km2(geom), source=source, source_detail=detail, parent_id=parent, created_by=user_id)
    db.add(r)
    await db.flush()
    audit(db, "region.created", actor=user_id, project=project_id, target=r.id, source=source)
    return r


@router.post("/projects/{project_id}/regions", status_code=201)
async def create_region(body: RegionIn, pm: AsEditor, user: CurrentUser, db: Db):
    p, _ = pm
    r = await _create(db, p.id, user.id, body.name, body.geometry, body.source, body.source_detail)
    await db.commit()
    return region_out(r)


class BatchIn(BaseModel):
    regions: list[RegionIn] = Field(min_length=1, max_length=200)
    merge: bool = False
    merged_name: str | None = None


@router.post("/projects/{project_id}/regions/batch", status_code=201)
async def create_regions(body: BatchIn, pm: AsEditor, user: CurrentUser, db: Db):
    """WS-06.e: one Region per feature, or one merged Region."""
    p, _ = pm
    if body.merge:
        g = unary_union([shape(clean_geometry(r.geometry)) for r in body.regions])
        out = [await _create(db, p.id, user.id, body.merged_name or body.regions[0].name, mapping(g), "uploaded", f"Merged from {len(body.regions)} features")]
    else:
        out = [await _create(db, p.id, user.id, r.name, r.geometry, r.source, r.source_detail) for r in body.regions]
    await db.commit()
    return [region_out(r) for r in out]


@router.post("/projects/{project_id}/regions/parse")
async def parse_upload(pm: AsEditor, file: Annotated[UploadFile, File()]):
    """Reads a GeoJSON, KML or zipped shapefile and lists its features with areas, so the user can
    choose (WS-06.e). Nothing is stored. Files without a coordinate system are refused."""
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise ApiError(413, "upload_too_large", "The file is larger than 20 MB.")
    name = (file.filename or "upload").lower()
    return await asyncio.to_thread(_parse, name, data)


def _parse(name: str, data: bytes) -> dict:
    import pyogrio

    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / Path(name).name
        path.write_bytes(data)
        if name.endswith(".zip"):
            with zipfile.ZipFile(path) as z:
                for m in z.namelist():
                    if ".." in m or m.startswith("/"):
                        raise ApiError(422, "upload_not_accepted", "The archive contains unsafe paths.")
                z.extractall(d)
            shps = list(Path(d).rglob("*.shp"))
            if not shps:
                raise ApiError(422, "upload_not_accepted", "The zip file contains no shapefile (.shp).")
            if not shps[0].with_suffix(".prj").exists():
                raise ApiError(422, "upload_not_accepted", "The shapefile has no coordinate system (.prj file). Add it and upload again.")
            path = shps[0]
        elif not name.endswith((".geojson", ".json", ".kml")):
            raise ApiError(422, "upload_not_accepted", "Upload a GeoJSON, KML or zipped shapefile.")
        try:
            info = pyogrio.read_info(path)
            meta, geoms, fields = _read_features(path)
        except ApiError:
            raise
        except Exception as e:
            raise ApiError(422, "upload_not_accepted", f"The file could not be read ({str(e)[:160]}).") from e
        if not info.get("crs"):
            raise ApiError(422, "upload_not_accepted", "The file has no coordinate system. Add one and upload again.")
    feats = []
    for i, (props, g) in enumerate(zip(meta, geoms)):
        if g is None or g.geom_type not in ("Polygon", "MultiPolygon"):
            continue
        gj = mapping(g)
        feats.append({"index": i, "properties": props, "geometry": gj, "area_km2": geodesic_area_km2(gj)})
    if not feats:
        raise ApiError(422, "upload_not_accepted", "The file has no polygon features.")
    name_field = next((f for f in fields if f.lower() in ("name", "district", "nam", "label", "title")), fields[0] if fields else None)
    return {"features": feats[:200], "fields": fields, "name_field": name_field, "truncated": len(feats) > 200}


def _read_features(path: Path):
    import numpy as np
    import pyogrio
    import shapely
    from pyproj import CRS, Transformer
    from shapely import from_wkb

    meta, _fids, geom_wkb, field_data = pyogrio.raw.read(path, force_2d=True)
    fields = list(meta["fields"])
    crs = meta.get("crs")
    t = None
    if crs and CRS.from_user_input(crs) != CRS.from_epsg(4326):
        t = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    geoms = []
    for w in geom_wkb:
        g = from_wkb(w) if w is not None else None
        if g is not None and t is not None:
            g = shapely.transform(g, lambda xy, t=t: np.column_stack(t.transform(xy[:, 0], xy[:, 1])))
        geoms.append(g)
    props = [{f: (field_data[j][i].item() if hasattr(field_data[j][i], "item") else field_data[j][i]) for j, f in enumerate(fields)} for i in range(len(geoms))]
    return props, geoms, fields


class RegionPatch(BaseModel):
    name: str = Field(min_length=1, max_length=120)


@router.patch("/projects/{project_id}/regions/{region_id}")
async def rename_region(region_id: str, body: RegionPatch, pm: AsEditor, user: CurrentUser, db: Db):
    p, _ = pm
    r = await db.get(Region, region_id)
    if not r or r.project_id != p.id or r.deleted_at:
        raise not_found("This Region")
    r.name = body.name.strip()
    await db.commit()
    return region_out(r)


@router.delete("/projects/{project_id}/regions/{region_id}", status_code=204)
async def delete_region(region_id: str, pm: AsEditor, user: CurrentUser, db: Db):
    """Results that used the Region keep their own copy of its geometry (ICU-IA-001 microcopy)."""
    p, _ = pm
    r = await db.get(Region, region_id)
    if not r or r.project_id != p.id or r.deleted_at:
        raise not_found("This Region")
    r.deleted_at = datetime.now(UTC)
    audit(db, "region.deleted", actor=user.id, project=p.id, target=r.id)
    await db.commit()


class BufferIn(BaseModel):
    km: float = Field(gt=0, le=100)
    name: str | None = None


@router.post("/projects/{project_id}/regions/{region_id}/buffer", status_code=201)
async def buffer_region(region_id: str, body: BufferIn, pm: AsEditor, user: CurrentUser, db: Db):
    p, _ = pm
    src = await db.get(Region, region_id)
    if not src or src.project_id != p.id or src.deleted_at:
        raise not_found("This Region")
    geom = buffer_km(src.geometry, body.km)
    r = await _create(db, p.id, user.id, body.name or f"{src.name.split(',')[0]}, {body.km:g} km buffer", geom, "buffer", f"Buffer of {body.km:g} km around {src.name}", parent=src.id)
    await db.commit()
    return region_out(r)


# ---------- gazetteer ----------

_last_call = 0.0
_cache: dict[str, list] = {}
_lock = asyncio.Lock()


async def find_places(q: str) -> list[dict]:
    """Up to five matches with type, parent and true extent (WS-06.d). Nominatim allows one request
    per second; results are cached."""
    global _last_call
    key = q.strip().lower()
    if key in _cache:
        return _cache[key]
    async with _lock:
        wait = 1.05 - (time.time() - _last_call)
        if wait > 0:
            await asyncio.sleep(wait)
        _last_call = time.time()
        try:
            from icurus.data.http import client

            async with client(timeout=10) as http:  # the shared client, so tests use recorded responses
                r = await http.get("https://nominatim.openstreetmap.org/search", params={"q": q, "format": "jsonv2", "polygon_geojson": 1, "limit": 8, "addressdetails": 1, "polygon_threshold": 0.0005}, headers={"User-Agent": "ICURUS research workspace (icurus.app)"})
        except httpx.HTTPError as e:
            raise ApiError(503, "provider_busy", "The place search is not answering. Try again in a few seconds.", {"retry_after": 8}) from e
    if r.status_code == 429:
        raise ApiError(429, "provider_busy", "The place search is busy. Try again in a few seconds.", {"retry_after": 8})
    out = []
    for m in r.json():
        g = m.get("geojson") or {}
        if g.get("type") in ("Polygon", "MultiPolygon"):
            geom = g
        else:
            # points and lines: use the bounding box so the extent is still honest
            s, n, w, e = (float(x) for x in m["boundingbox"])
            geom = {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}
        addr = m.get("address", {})
        parent = ", ".join(x for x in (addr.get("state_district") or addr.get("county"), addr.get("state"), addr.get("country")) if x)
        out.append({"name": m.get("name") or m["display_name"].split(",")[0], "display_name": m["display_name"], "type": (m.get("addresstype") or m.get("type") or "place").replace("_", " "), "parent": parent, "geometry": geom, "area_km2": geodesic_area_km2(geom), "lat": float(m["lat"]), "lon": float(m["lon"]), "osm": f"{m.get('osm_type')}/{m.get('osm_id')}"})
        if len(out) == 5:
            break
    _cache[key] = out
    return out


@router.get("/projects/{project_id}/places")
async def places(q: str, pm: AsViewer):
    if len(q.strip()) < 2:
        return []
    return await find_places(q)


def region_payload(r: Region) -> dict:
    return json.loads(json.dumps({"id": r.id, "name": r.name, "geometry": r.geometry, "area_km2": r.area_km2}))
