"""Target resolution (spec p. 30 Table 15), deterministic and after extraction.

earth_geographic: Project Regions by name, then the existing gazetteer, then Open-Meteo
geocoding; an ambiguous name becomes a clarify question with options. sky_icrs: coordinate
parsing, then the CDS Sesame name resolver (the service astroquery uses; G-18). heliographic:
NOAA active region numbers from SWPC solar_regions. selenographic: the IAU nomenclature reference
table (G-17). station: the FDSN station service. global: nothing to resolve.
"""

from __future__ import annotations

import json
import math
import re
import xml.etree.ElementTree as ET
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from icurus.data.http import client
from icurus.understand.schema import Target

OPEN_METEO_GEOCODE = "https://geocoding-api.open-meteo.com/v1/search"
SESAME = "https://cds.unistra.fr/cgi-bin/nph-sesame/-oxp/SNV"
SWPC_REGIONS = "https://services.swpc.noaa.gov/json/solar_regions.json"
FDSN_STATION = "https://service.earthscope.org/fdsnws/station/1/query"
NOMENCLATURE_KEY = "reference/iau/moon_nomenclature.json"


@dataclass
class Resolved:
    text: str
    frame: str
    role: str
    name: str
    geometry: dict | None = None  # GeoJSON on Earth
    coordinates: dict | None = None  # sky, Sun, Moon, station positions
    source: str = ""
    region_id: str | None = None
    assumptions: list[str] = field(default_factory=list)


@dataclass
class Clarify:
    question: str
    options: list[dict[str, Any]]


@dataclass
class Unresolved:
    text: str
    frame: str
    reason: str


Outcome = Resolved | Clarify | Unresolved


# ---------- Earth ----------


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s.lower())).strip()


def _box(lat: float, lon: float, km: float = 5) -> dict:
    dlat = km / 111.32
    dlon = km / (111.32 * max(0.1, math.cos(math.radians(lat))))
    return {"type": "Polygon", "coordinates": [[[lon - dlon, lat - dlat], [lon + dlon, lat - dlat], [lon + dlon, lat + dlat], [lon - dlon, lat + dlat], [lon - dlon, lat - dlat]]]}


async def open_meteo_geocode(name: str) -> list[dict]:
    async with client() as http:
        r = await http.get(OPEN_METEO_GEOCODE, params={"name": name, "count": 5, "language": "en", "format": "json"})
    r.raise_for_status()
    out = []
    for m in r.json().get("results") or []:
        parent = ", ".join(x for x in (m.get("admin1"), m.get("country")) if x)
        out.append({"name": m["name"], "parent": parent, "type": m.get("feature_code", "place"), "lat": m["latitude"], "lon": m["longitude"], "geometry": _box(m["latitude"], m["longitude"]), "source": "Open-Meteo geocoding"})
    return out


async def resolve_earth(t: Target, regions: list[dict], places: Callable[[str], Awaitable[list[dict]]] | None = None, geocode: Callable[[str], Awaitable[list[dict]]] = open_meteo_geocode) -> Outcome:
    """`regions` are the Project's live Regions ({id, name, geometry}); `places` is the existing
    gazetteer (`api.routes.regions.find_places`)."""
    q = _norm(t.text)
    exact = [r for r in regions if _norm(r["name"]) == q] or [r for r in regions if _norm(r["name"]).startswith(q + " ")]
    if exact:
        r = exact[0]
        return Resolved(t.text, "earth_geographic", t.role, r["name"], geometry=r["geometry"], source="Project Region", region_id=r["id"])
    matches: list[dict] = []
    if places is not None:
        try:
            matches = [{**m, "source": "OpenStreetMap gazetteer"} for m in await places(t.text)]
        except Exception:  # noqa: BLE001 - the next resolver tries
            matches = []
    if not matches:
        matches = await geocode(t.text)
    if not matches:
        # If prepositional phrases like "near", "around", "off", "outside", "close to" are used
        parts = re.split(r"\b(?:near|around|off|outside|close to)\b", t.text, flags=re.IGNORECASE)
        if len(parts) > 1:
            for p in reversed(parts):
                p_clean = p.strip()
                if p_clean:
                    matches = await geocode(p_clean)
                    if matches:
                        break
    if not matches:
        return Unresolved(t.text, "earth_geographic", "No place with this name was found.")

    same = [m for m in matches if _norm(m["name"]) == q]
    distinct = {(_norm(m["name"]), m.get("parent", "")) for m in same}
    if len(distinct) > 1:
        return Clarify(
            f"Which {t.text} do you mean?",
            [
                {
                    "label": f"{m['name']}, {m['parent']}" if m.get("parent") else m["name"],
                    "value": f"{m['name']}, {m['parent']}" if m.get("parent") else m["name"],
                    "frame": "earth_geographic",
                    "name": m["name"],
                    "parent": m.get("parent", ""),
                    "geometry": m["geometry"],
                    "lat": m.get("lat"),
                    "lon": m.get("lon"),
                }
                for m in same[:5]
            ],
        )
    m = (same or matches)[0]
    label = f"{m['name']}, {m['parent']}" if m.get("parent") else m["name"]
    return Resolved(t.text, "earth_geographic", t.role, label, geometry=m["geometry"], source=m["source"], assumptions=[] if same else [f"\"{t.text}\" is taken to mean {label}"])


# ---------- sky ----------

_DEC = re.compile(r"ra\s*[:=]?\s*(-?\d+(?:\.\d+)?)\s*(?:deg|°)?\s*,?\s*dec\s*[:=]?\s*([+-]?\d+(?:\.\d+)?)", re.IGNORECASE)
_SEX = re.compile(r"(\d{1,2})[h:\s](\d{1,2})[m:\s](\d{1,2}(?:\.\d+)?)s?\s*,?\s*([+-]?)(\d{1,2})[d°:\s](\d{1,2})[m':\s](\d{1,2}(?:\.\d+)?)", re.IGNORECASE)


def parse_sky(text: str) -> tuple[float, float] | None:
    if m := _DEC.search(text):
        return float(m.group(1)), float(m.group(2))
    if m := _SEX.search(text):
        h, mi, s, sign, d, dm, ds = m.groups()
        ra = 15 * (int(h) + int(mi) / 60 + float(s) / 3600)
        dec = int(d) + int(dm) / 60 + float(ds) / 3600
        return ra, -dec if sign == "-" else dec
    return None


async def resolve_sky(t: Target) -> Outcome:
    if pos := parse_sky(t.text):
        return Resolved(t.text, "sky_icrs", t.role, t.text, coordinates={"ra_deg": pos[0], "dec_deg": pos[1]}, source="coordinates as written")
    async with client() as http:
        r = await http.get(f"{SESAME}?{t.text.strip()}")
    if r.status_code != 200:
        return Unresolved(t.text, "sky_icrs", "The name resolver is not answering.")
    try:
        root = ET.fromstring(r.text)
    except ET.ParseError:
        return Unresolved(t.text, "sky_icrs", "The name resolver gave an unreadable reply.")
    res = root.find(".//Resolver")
    if res is None or res.find("jradeg") is None:
        return Unresolved(t.text, "sky_icrs", "No object with this name is known to SIMBAD, NED or VizieR.")
    otype = (res.findtext("otype") or "").strip()
    name = (res.findtext("oname") or t.text).strip()
    return Resolved(t.text, "sky_icrs", t.role, name, coordinates={"ra_deg": float(res.findtext("jradeg")), "dec_deg": float(res.findtext("jdedeg")), "object_type": otype}, source=f"CDS Sesame ({res.get('name', 'SIMBAD')})")


# ---------- Sun ----------


async def resolve_sun(t: Target) -> Outcome:
    m = re.search(r"\b(?:ar|noaa|region)\s*(\d{4,5})\b", t.text, re.IGNORECASE)
    if not m:
        return Resolved(t.text, "heliographic", t.role, "the solar disk", source="whole disk")
    n = int(m.group(1))
    swpc = n - 10000 if n > 10000 else n  # SWPC lists AR 13664 as region 3664
    async with client() as http:
        r = await http.get(SWPC_REGIONS)
    r.raise_for_status()
    rows = [x for x in r.json() if int(x.get("region") or 0) in (swpc, n)]
    if not rows:
        return Unresolved(t.text, "heliographic", f"AR {n} is not in the current NOAA SWPC list, which covers recent days only.")
    rows.sort(key=lambda x: x.get("observed_date") or "")
    last = rows[-1]
    return Resolved(t.text, "heliographic", t.role, f"AR {n if n > 10000 else n + 10000}", coordinates={"latitude": last.get("latitude"), "longitude": last.get("longitude"), "location": last.get("location"), "first_observed": rows[0].get("observed_date"), "last_observed": last.get("observed_date")}, source="NOAA SWPC solar regions")


# ---------- Moon ----------


def _nomenclature() -> list[dict]:
    from icurus.core.storage import store

    s = store()
    if not s.exists(NOMENCLATURE_KEY):
        return []
    return json.loads(s.get_bytes(NOMENCLATURE_KEY))


async def resolve_moon(t: Target, table: list[dict] | None = None) -> Outcome:
    rows = table if table is not None else _nomenclature()
    if not rows:
        return Unresolved(t.text, "selenographic", "The lunar nomenclature table is not loaded (run icurus-seed-nomenclature).")
    q = _norm(re.sub(r"\b(crater|the|floor of|rim of|mons|mare)\b", " ", t.text, flags=re.IGNORECASE))
    hits = [r for r in rows if _norm(r["name"]) == q] or [r for r in rows if _norm(r["name"]).startswith(q)]
    if not hits:
        return Unresolved(t.text, "selenographic", "No named lunar feature matches.")
    r = hits[0]
    return Resolved(t.text, "selenographic", t.role, r["name"], coordinates={"latitude": r["lat"], "longitude": r["lon"], "diameter_km": r.get("diameter_km"), "feature_type": r.get("type")}, source="IAU planetary nomenclature")


# ---------- stations ----------


def _station_rows(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        p = line.split("|")
        out.append({"network": p[0], "station": p[1], "lat": float(p[2]), "lon": float(p[3]), "elevation_m": float(p[4] or 0), "site": p[5], "start": p[6], "end": p[7] if len(p) > 7 else ""})
    return out


async def resolve_station(t: Target, near: tuple[float, float] | None = None) -> Outcome:
    m = re.search(r"\b([A-Z0-9]{1,2})\.([A-Z0-9]{3,5})\b", t.text)
    params: dict[str, Any] = {"level": "station", "format": "text"}
    if m:
        params |= {"network": m.group(1), "station": m.group(2)}
    elif near:
        params |= {"latitude": near[0], "longitude": near[1], "maxradius": 2}
    else:
        return Unresolved(t.text, "station", "Name a station as NETWORK.STATION, or a place to search near.")
    async with client() as http:
        r = await http.get(FDSN_STATION, params=params)
    if r.status_code == 204 or not r.text.strip():
        return Unresolved(t.text, "station", "No station with data was found.")
    r.raise_for_status()
    rows = _station_rows(r.text)
    if near and not m:
        rows.sort(key=lambda s: (s["lat"] - near[0]) ** 2 + ((s["lon"] - near[1]) * math.cos(math.radians(near[0]))) ** 2)
    s = rows[0]
    return Resolved(t.text, "station", t.role, f"{s['network']}.{s['station']}", coordinates={"latitude": s["lat"], "longitude": s["lon"], "elevation_m": s["elevation_m"], "site": s["site"]}, source="FDSN station service", assumptions=[] if m else [f"The nearest station with data is {s['network']}.{s['station']} ({s['site']})"])


# ---------- all ----------


async def resolve(t: Target, regions: list[dict] | None = None, places: Callable[[str], Awaitable[list[dict]]] | None = None, near: tuple[float, float] | None = None) -> Outcome:
    if t.frame == "earth_geographic":
        return await resolve_earth(t, regions or [], places)
    if t.frame == "sky_icrs":
        return await resolve_sky(t)
    if t.frame == "heliographic":
        return await resolve_sun(t)
    if t.frame == "selenographic":
        return await resolve_moon(t)
    if t.frame == "station":
        return await resolve_station(t, near)
    return Resolved(t.text, "global", t.role, t.text, source="global")
