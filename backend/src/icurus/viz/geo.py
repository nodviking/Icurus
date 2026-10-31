"""Checks between a task's raw output and what is drawn: nothing reaches a chart or the map unless
it is a real value at a valid place and time. Values that fail are dropped and counted, never
repaired or filled in, and a visual left with no real values is withheld with the reason."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any

MAP_TYPES = ("map_points",)
GEOMETRY_TYPES = ("Point", "MultiPoint", "LineString", "MultiLineString", "Polygon", "MultiPolygon")


def valid_lonlat(lon: Any, lat: Any) -> bool:
    return isinstance(lon, (int, float)) and isinstance(lat, (int, float)) and math.isfinite(lon) and math.isfinite(lat) and -180 <= lon <= 180 and -90 <= lat <= 90


def _time_ok(v: Any) -> bool:
    if not isinstance(v, str):
        return False
    try:
        datetime.fromisoformat(v)
    except ValueError:
        return False
    return True


def clean_geometry(geom: dict | None) -> dict | None:
    """A GeoJSON geometry in WGS84 that can be drawn, or None. Coordinates outside longitude and
    latitude mean another coordinate system, which is refused rather than guessed at."""
    if not geom or geom.get("type") not in GEOMETRY_TYPES:
        return None
    from shapely.geometry import mapping, shape
    from shapely.validation import make_valid

    try:
        g = shape(geom)
    except Exception:  # noqa: BLE001 - malformed input is the case being checked
        return None
    if g.is_empty:
        return None
    w, s, e, n = g.bounds
    if not (valid_lonlat(w, s) and valid_lonlat(e, n)):
        return None
    if not g.is_valid:
        g = make_valid(g)
        if g.is_empty:
            return None
        return mapping(g)
    return geom


def clean_table(table: dict[str, Any], vtype: str) -> tuple[dict[str, Any] | None, list[str]]:
    """The table without non-finite numbers and rows with an unreadable time or impossible place.
    Returns (table or None, problems). Missing values stay as gaps (null); they are never invented."""
    cols = list(table.get("columns") or [])
    rows = list(table.get("rows") or [])
    if not rows:
        return None, ["the data source returned no values"]
    problems: list[str] = []
    time_col = cols.index("time") if "time" in cols else None
    lon, lat = (cols.index("lon"), cols.index("lat")) if {"lon", "lat"} <= set(cols) else (None, None)
    kept, bad_time, bad_place, missing = [], 0, 0, 0
    for row in rows:
        r = list(row) if isinstance(row, (list, tuple)) else [row]
        if time_col is not None and time_col < len(r) and not _time_ok(r[time_col]):
            bad_time += 1
            continue
        if lon is not None and not valid_lonlat(r[lon], r[lat]):
            bad_place += 1
            continue
        for i, v in enumerate(r):
            if isinstance(v, float) and not math.isfinite(v):
                r[i] = None
                missing += 1
        kept.append(r)
    if bad_time:
        problems.append(f"{bad_time} rows with an unreadable time were left out")
    if bad_place:
        problems.append(f"{bad_place} rows outside valid longitude and latitude were left out")
    if missing:
        problems.append(f"{missing} missing values are shown as gaps")
    values = [v for r in kept for i, v in enumerate(r) if i != time_col and v is not None]
    if not kept or not values:
        return None, problems or ["the data source returned no usable values"]
    return {**table, "rows": kept}, problems


def answer_geo(visuals: list, target: dict | None, notes: list[str] | None = None) -> dict | None:
    """What an answer can put on the map: the place it is about and any located observations, as
    validated GeoJSON. None when it has nothing geographic: the map then shows an empty state."""
    features: list[dict] = []
    if target and target.get("geometry"):
        geom = clean_geometry(target["geometry"])
        if geom:
            features.append({"type": "Feature", "geometry": geom, "properties": {"role": "place", "name": target.get("name", "")}})
        elif notes is not None:
            notes.append(f"The outline of {target.get('name', 'the place')} is not valid longitude and latitude, so it is not on the map.")
    for v in visuals:
        if v.type not in MAP_TYPES or not v.table:
            continue
        cols = v.table["columns"]
        if not {"lon", "lat"} <= set(cols):
            continue
        for row in v.table["rows"]:
            props = dict(zip(cols, row, strict=False))
            lon, lat = props.pop("lon"), props.pop("lat")
            if valid_lonlat(lon, lat):
                features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": {"role": "observation", "visual": v.id, **props}})
    if not features:
        return None
    from shapely.geometry import shape

    bounds = [shape(f["geometry"]).bounds for f in features]
    return {"type": "FeatureCollection", "features": features, "bbox": [min(b[0] for b in bounds), min(b[1] for b in bounds), max(b[2] for b in bounds), max(b[3] for b in bounds)]}
