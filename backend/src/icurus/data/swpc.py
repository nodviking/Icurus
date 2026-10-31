"""NOAA SWPC space weather connectors (spec p. 46). Real-time products cover recent days; older Kp
comes from the GFZ Potsdam Kp series, loaded as a reference file (verify at build)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from icurus.data import base
from icurus.data.base import Connector
from icurus.data.http import client
from icurus.data.reference import ReferenceSeries
from icurus.engine.errors import EngineError
from icurus.understand.timeparse import Interval

BASE = "https://services.swpc.noaa.gov"
LICENCE = "Public domain (US Government work); NOAA attribution requested"
ATTR = "NOAA Space Weather Prediction Center"
REALTIME_DAYS = 6


def _t(s: str) -> str:
    s = s.strip().replace(" ", "T")
    s = s.split(".")[0]
    return s if s.endswith("Z") else s + "Z"


def _rows(payload: Any) -> list[dict]:
    """SWPC products are either arrays of arrays with a header row, or arrays of objects."""
    if payload and isinstance(payload[0], list):
        head = [h.lower() for h in payload[0]]
        return [dict(zip(head, r, strict=False)) for r in payload[1:]]
    return [{k.lower(): v for k, v in r.items()} for r in payload]


def _in(t: str, iv: Interval | None) -> bool:
    if iv is None:
        return True
    return iv.start <= datetime.fromisoformat(t) < iv.end


async def _get(path: str) -> Any:
    async with client() as http:
        r = await http.get(BASE + path)
    if r.status_code >= 400:
        raise EngineError("input_unavailable", f"NOAA SWPC answered {r.status_code} for {path}.", recovery="Try again in a few minutes.")
    return r.json()


class GfzKp(ReferenceSeries):
    id = "reference.gfz_kp"
    url = "https://kp.gfz-potsdam.de/app/files/Kp_ap_since_1932.txt"

    def parse(self, text: str) -> dict:
        times, values = [], []
        for line in text.splitlines():
            if not line.strip() or line.startswith("#"):
                continue
            p = line.split()
            y, m, d, hh = int(p[0]), int(p[1]), int(p[2]), float(p[3])
            kp = float(p[7])
            if kp < 0:
                continue
            times.append(datetime(y, m, d, int(hh), tzinfo=UTC).isoformat().replace("+00:00", "Z"))
            values.append(kp)
        return {"times": times, "values": values, "unit": "1", "measurand": "kp", "cadence": "3h"}


class Kp(Connector):
    id = "data.swpc.kp"
    produces = "index_series"
    licence = LICENCE
    attribution = ATTR + "; GFZ Potsdam for the Kp archive"

    async def fetch(self, target, iv: Interval | None, params: dict) -> dict:
        now = base.now()
        cutoff = now - timedelta(days=REALTIME_DAYS)
        times: list[str] = []
        values: list[float] = []
        parts: list[str] = []
        if iv is not None and iv.start < cutoff:
            hist = await GfzKp().load()
            parts.append("GFZ Potsdam Kp archive")
            for t, v in zip(hist["times"], hist["values"], strict=True):
                if _in(t, iv):
                    times.append(t)
                    values.append(v)
        if iv is None or iv.end >= cutoff:
            parts.append("NOAA SWPC real time")
            for r in _rows(await _get("/products/noaa-planetary-k-index.json")):
                t = _t(r["time_tag"])
                if _in(t, iv) and t not in times:
                    times.append(t)
                    values.append(float(r.get("kp") or r.get("kp_index")))
        order = sorted(range(len(times)), key=times.__getitem__)
        return {"times": [times[i] for i in order], "values": [values[i] for i in order], "unit": "1", "measurand": "kp", "cadence": "3h", "sources": parts}


class _Realtime(Connector):
    licence = LICENCE
    attribution = ATTR

    def _check(self, iv: Interval | None) -> None:
        if iv is not None and iv.end < base.now() - timedelta(days=7):
            raise EngineError("input_unavailable", f"{self.id} covers the last 7 days only; the archive for older dates is not loaded.", recovery="Ask about the last week, or use the Kp archive.")


class GoesXray(_Realtime):
    id = "data.swpc.goes_xray"
    produces = "flux_timeseries"

    async def fetch(self, target, iv, params):
        self._check(iv)
        band = params.get("energy", "0.1-0.8nm")
        rows = [r for r in await _get("/json/goes/primary/xrays-7-day.json") if r.get("energy") == band and _in(_t(r["time_tag"]), iv)]
        return {"times": [_t(r["time_tag"]) for r in rows], "values": [float(r["flux"]) for r in rows], "unit": "W/m^2", "measurand": "xray_flux", "energy": band, "satellite": rows[0].get("satellite") if rows else None}


class SolarWind(_Realtime):
    """Real-time solar wind at L1 (`/json/rtsw/rtsw_wind_1m.json`): rows from ACE and DSCOVR, of
    which the active spacecraft's are kept."""

    id = "data.swpc.solar_wind"
    produces = "point_timeseries"

    async def fetch(self, target, iv, params):
        self._check(iv)
        rows = [r for r in await _get("/json/rtsw/rtsw_wind_1m.json") if r.get("active") and _in(_t(r["time_tag"]), iv)]
        rows.sort(key=lambda r: r["time_tag"])

        def col(name):
            return [float(r[name]) if r.get(name) is not None else None for r in rows]

        return {"times": [_t(r["time_tag"]) for r in rows], "variables": {"speed": {"values": col("proton_speed"), "unit": "km/s"}, "density": {"values": col("proton_density"), "unit": "1/cm^3"}, "temperature": {"values": col("proton_temperature"), "unit": "K"}}, "lat": None, "lon": None, "location": "L1", "spacecraft": sorted({r.get("source") for r in rows if r.get("source")})}


class SolarRegions(_Realtime):
    id = "data.swpc.solar_regions"
    produces = "object_list_with_geometry"

    async def fetch(self, target, iv, params):
        rows = await _get("/json/solar_regions.json")
        keep = [r for r in rows if iv is None or _in(r["observed_date"] + "T00:00:00Z", iv) or iv.end > base.now() - timedelta(days=1)]
        return {"objects": [{"region": r.get("region"), "observed_date": r.get("observed_date"), "latitude": r.get("latitude"), "longitude": r.get("longitude"), "location": r.get("location"), "area": r.get("area"), "spot_class": r.get("spot_class"), "mag_class": r.get("mag_class")} for r in keep]}


class Aurora(_Realtime):
    id = "data.swpc.aurora"
    produces = "gridded_field_2d"

    async def fetch(self, target, iv, params):
        d = await _get("/json/ovation_aurora_latest.json")
        return {"points": [[float(a), float(b), float(c)] for a, b, c in d["coordinates"]], "unit": "percent", "measurand": "aurora_probability", "observation_time": d.get("Observation Time"), "forecast_time": d.get("Forecast Time"), "order": ["longitude", "latitude", "value"]}


class Alerts(_Realtime):
    id = "data.swpc.alerts"
    produces = "text_records"

    async def fetch(self, target, iv, params):
        rows = await _get("/products/alerts.json")
        return {"records": [{"product_id": r.get("product_id"), "issued": _t(r["issue_datetime"]), "message": r.get("message", "")} for r in rows if _in(_t(r["issue_datetime"]), iv)]}
