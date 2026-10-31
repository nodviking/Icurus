"""FDSN stations (spec p. 47). The FDSN station web service is called directly in its text format
(the request ObsPy's client makes); channels HH? or BH? with data in the window."""

from __future__ import annotations

from icurus.data.base import Connector
from icurus.data.geo import point_of
from icurus.data.http import client
from icurus.engine.errors import EngineError

URL = "https://service.earthscope.org/fdsnws/station/1/query"


class FdsnStations(Connector):
    id = "data.fdsn.stations"
    produces = "station_list"
    licence = "FDSN data centre terms (EarthScope and others)"
    attribution = "EarthScope Consortium FDSN station service"
    ttl_kind = "archive"

    async def fetch(self, target, iv, params):
        lat, lon = point_of(target)
        q = {"latitude": lat, "longitude": lon, "maxradius": params.get("maxradius", 2.0), "channel": params.get("channel", "HH?,BH?"), "level": "channel", "format": "text"}
        if iv is not None:
            q |= {"starttime": iv.start.strftime("%Y-%m-%dT%H:%M:%S"), "endtime": iv.end.strftime("%Y-%m-%dT%H:%M:%S")}
        async with client(timeout=60) as http:
            r = await http.get(URL, params=q)
        if r.status_code == 204:
            return {"stations": [], "query": q}
        if r.status_code >= 400:
            raise EngineError("input_unavailable", f"The FDSN station service answered {r.status_code}.")
        stations: dict[str, dict] = {}
        for line in r.text.splitlines():
            if not line.strip() or line.startswith("#"):
                continue
            p = line.split("|")
            # Network|Station|Location|Channel|Latitude|Longitude|Elevation|Depth|Azimuth|Dip|SensorDescription|Scale|ScaleFreq|ScaleUnits|SampleRate|StartTime|EndTime
            key = f"{p[0]}.{p[1]}"
            s = stations.setdefault(key, {"network": p[0], "station": p[1], "lat": float(p[4]), "lon": float(p[5]), "elevation_m": float(p[6] or 0), "channels": [], "sample_rates": []})
            s["channels"].append(f"{p[2]}.{p[3]}" if p[2] else p[3])
            if len(p) > 14 and p[14]:
                s["sample_rates"].append(float(p[14]))
        return {"stations": list(stations.values()), "query": q}
