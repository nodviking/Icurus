"""Lunar reference connectors (spec p. 21 and p. 30): the IAU nomenclature and the Robbins crater
catalogue, both static tables kept in the reference store (G-17: files instead of PostGIS
tables) and loaded by seed scripts.
"""

from __future__ import annotations

import io
import math

from icurus.algorithms.planetary_geo import MOON_RADIUS_KM, moon_distance_km
from icurus.core.storage import store
from icurus.data.base import Connector, RateLimit
from icurus.engine.errors import EngineError

ROBBINS_KEY = "reference/robbins/craters.parquet"


def moon_position(target: dict | None) -> tuple[float, float, float | None]:
    c = (target or {}).get("coordinates") or {}
    if "latitude" in c and "longitude" in c:
        return float(c["latitude"]), float(c["longitude"]), c.get("diameter_km")
    raise EngineError("invalid_input", "This source needs a lunar feature or position.")


def surface_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    return moon_distance_km(lat1, lon1, lat2, lon2)


class IauNomenclature(Connector):
    """A named lunar feature with its centre and diameter."""

    id = "data.iau.nomenclature"
    produces = "target"
    licence = "IAU WGPSN / USGS Gazetteer of Planetary Nomenclature"
    attribution = "Gazetteer of Planetary Nomenclature, IAU Working Group for Planetary System Nomenclature"
    rate = RateLimit(per_minute=600)
    ttl_kind = "static"

    async def fetch(self, target, iv, params):
        from icurus.understand.resolve import Resolved, resolve_moon
        from icurus.understand.schema import Target

        text = params.get("name") or (target or {}).get("text") or (target or {}).get("name")
        if not text:
            raise EngineError("invalid_input", "Name a lunar feature.")
        r = await resolve_moon(Target(text=text, frame="selenographic", role="subject"))
        if not isinstance(r, Resolved):
            raise EngineError("input_unavailable", r.reason)
        return {"name": r.name, "frame": "selenographic", "coordinates": r.coordinates, "source": r.source}


class RobbinsCraters(Connector):
    """Craters of 1 km and larger inside a circle on the Moon (Robbins 2019)."""

    id = "data.robbins.craters"
    produces = "object_list_with_geometry"
    licence = "Robbins (2019) catalogue, public research data"
    attribution = "Robbins, S. J. (2019), A new global database of lunar impact craters >1 to 2 km, JGR Planets"
    rate = RateLimit(per_minute=600)
    ttl_kind = "static"

    async def fetch(self, target, iv, params):
        import asyncio

        lat, lon, diameter = moon_position(target)
        radius = float(params.get("radius_km") or (diameter / 2 if diameter else 10))
        if not store().exists(ROBBINS_KEY):
            raise EngineError("input_unavailable", "The Robbins crater catalogue is not loaded (run icurus-seed-robbins).")
        return await asyncio.to_thread(craters_within, lat, lon, radius, float(params.get("min_diameter_km", 1)))


def craters_within(lat: float, lon: float, radius_km: float, min_d: float) -> dict:
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    t = pq.read_table(io.BytesIO(store().get_bytes(ROBBINS_KEY)))
    dlat = math.degrees(radius_km / MOON_RADIUS_KM)
    t = t.filter(pc.and_(pc.and_(pc.greater_equal(t["lat"], lat - dlat), pc.less_equal(t["lat"], lat + dlat)), pc.greater_equal(t["diameter_km"], min_d)))
    rows = []
    for r in t.to_pylist():
        lon_r = r["lon"] - 360 if r["lon"] > 180 else r["lon"]
        d = surface_km(lat, lon, r["lat"], lon_r)
        if d <= radius_km:
            rows.append({"id": str(r.get("id", "")), "lat": r["lat"], "lon": lon_r, "diameter_km": r["diameter_km"], "distance_km": d})
    # area of a spherical cap of this radius
    area = 2 * math.pi * MOON_RADIUS_KM**2 * (1 - math.cos(radius_km / MOON_RADIUS_KM))
    return {"objects": sorted(rows, key=lambda x: -x["diameter_km"]), "count": len(rows), "area_km2": area, "radius_km": radius_km, "min_diameter_km": min_d, "centre": {"lat": lat, "lon": lon}}
