"""The USGS earthquake catalogue (spec p. 46): large windows are split by year to respect the
service's result limit; recent windows are cached for 1 hour, closed years for 30 days."""

from __future__ import annotations

from datetime import UTC, datetime

from icurus.data.base import Connector, is_recent
from icurus.data.geo import point_of
from icurus.data.http import client
from icurus.engine.errors import EngineError

URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"


def year_windows(start: datetime, end: datetime) -> list[tuple[datetime, datetime]]:
    out, a = [], start
    while a < end:
        b = min(datetime(a.year + 1, 1, 1, tzinfo=UTC), end)
        out.append((a, b))
        a = b
    return out


class UsgsCatalogue(Connector):
    id = "data.usgs.catalogue"
    produces = "event_catalogue"
    licence = "Public domain (US Government work, USGS)"
    attribution = "U.S. Geological Survey, ANSS Comprehensive Catalog"

    def ttl(self, iv, params):
        from icurus.data.base import ttl_for

        return ttl_for("forecast") if iv is None or is_recent(iv.end) else ttl_for("archive")

    async def fetch(self, target, iv, params):
        if iv is None:
            raise EngineError("invalid_input", "The earthquake catalogue needs a time window.")
        lat, lon = point_of(target)
        radius = float(params.get("maxradiuskm", 100))
        minmag = float(params.get("minmagnitude", 2.5))
        events = []
        async with client(timeout=60) as http:
            for a, b in year_windows(iv.start, iv.end):
                r = await http.get(URL, params={"format": "geojson", "starttime": a.strftime("%Y-%m-%dT%H:%M:%S"), "endtime": b.strftime("%Y-%m-%dT%H:%M:%S"), "latitude": lat, "longitude": lon, "maxradiuskm": radius, "minmagnitude": minmag, "orderby": "time"})
                if r.status_code >= 400:
                    raise EngineError("input_unavailable", f"The USGS catalogue answered {r.status_code}.", recovery="Try again in a few minutes.")
                for f in r.json().get("features", []):
                    p, c = f["properties"], f["geometry"]["coordinates"]
                    events.append({"id": f["id"], "time": datetime.fromtimestamp(p["time"] / 1000, UTC).isoformat().replace("+00:00", "Z"), "lon": c[0], "lat": c[1], "depth_km": c[2], "magnitude": p.get("mag"), "mag_type": p.get("magType"), "place": p.get("place"), "type": p.get("type")})
        events.sort(key=lambda e: e["time"])
        return {"events": events, "query": {"lat": lat, "lon": lon, "maxradiuskm": radius, "minmagnitude": minmag}, "units": {"magnitude": "1", "depth_km": "km"}}
