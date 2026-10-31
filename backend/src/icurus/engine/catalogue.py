"""Public catalogues through STAC (ICU-VIS-001 §11.1): collection records with licences (R-19),
scene search, best-scene choice and reading Region windows of COGs onto the analysis grid.

Microsoft Planetary Computer is the default; data is read as COG windows covering the Region.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import date, datetime

import numpy as np

from icurus.engine.errors import EngineError
from icurus.engine.geo import Grid

log = logging.getLogger("icurus.catalogue")
STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"


@dataclass(frozen=True)
class Collection:
    id: str
    title: str
    provider: str
    kind: str  # optical | sar | dem | water | landcover
    resolution_m: float
    licence: str
    attribution: str
    bands: dict[str, str]  # standard name -> asset key
    cloud: bool = False


COLLECTIONS: dict[str, Collection] = {
    c.id: c
    for c in [
        Collection(
            "sentinel-2-l2a",
            "Sentinel-2 Level-2A",
            "ESA, Copernicus",
            "optical",
            10,
            "Copernicus open data licence",
            "Contains modified Copernicus Sentinel data [year], processed by ESA",
            {"blue": "B02", "green": "B03", "red": "B04", "nir": "B08", "swir1": "B11", "swir2": "B12", "scl": "SCL"},
            cloud=True,
        ),
        Collection(
            "landsat-c2-l2",
            "Landsat 8 and 9 Collection 2 Level-2",
            "USGS",
            "optical",
            30,
            "Public domain",
            "Landsat imagery courtesy of the U.S. Geological Survey",
            {"blue": "blue", "green": "green", "red": "red", "nir": "nir08", "swir1": "swir16", "swir2": "swir22", "qa": "qa_pixel"},
            cloud=True,
        ),
        Collection("sentinel-1-rtc", "Sentinel-1 Radiometrically Terrain Corrected", "ESA, Copernicus; RTC by Microsoft", "sar", 10, "Copernicus open data licence; RTC product CC BY 4.0", "Contains modified Copernicus Sentinel data [year]; RTC processing by Catalyst", {"vv": "vv", "vh": "vh"}),
        Collection("cop-dem-glo-30", "Copernicus DEM GLO-30", "ESA, Copernicus", "dem", 30, "Copernicus DEM licence", "Copernicus DEM © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA", {"elevation": "data"}),
        Collection("jrc-gsw", "JRC Global Surface Water", "European Commission JRC", "water", 30, "Open; attribution required", "Source: EC JRC/Google, Pekel et al. (2016)", {"occurrence": "occurrence"}),
        Collection("esa-worldcover", "ESA WorldCover", "ESA", "landcover", 10, "CC BY 4.0", "© ESA WorldCover project / Contains modified Copernicus Sentinel data processed by ESA WorldCover consortium", {"map": "map"}),
    ]
}

WORLDCOVER_CLASSES = {10: "Tree cover", 20: "Shrubland", 30: "Grassland", 40: "Cropland", 50: "Built-up", 60: "Bare or sparse vegetation", 70: "Snow and ice", 80: "Permanent water", 90: "Herbaceous wetland", 95: "Mangroves", 100: "Moss and lichen"}


def _client():
    import pystac_client

    return pystac_client.Client.open(STAC_URL)


def _items(items: list) -> list:
    """Items travel between steps as plain dicts (cacheable, unsigned); they are signed only when
    read, because signed URLs expire."""
    import planetary_computer
    import pystac

    return [planetary_computer.sign(pystac.Item.from_dict(i) if isinstance(i, dict) else i) for i in items]


def _with_retry(fn, what: str, attempts: int = 4):
    """Provider busy (HTTP 429 or 5xx): back off and try again, then report it plainly."""
    delay = 2.0
    for i in range(attempts):
        try:
            return fn()
        except Exception as e:
            text = str(e)
            busy = any(s in text for s in ("429", "Too Many", "503", "502", "504", "timed out", "Timeout", "Connection"))
            if not busy or i == attempts - 1:
                if busy:
                    raise EngineError("provider_busy", f"The catalogue is busy ({what}). Try again in a minute.", retry_after=60) from e
                raise
            log.warning("%s: provider busy (%s), retrying in %.0fs", what, text[:120], delay)
            time.sleep(delay)
            delay *= 2


def item_summary(item) -> dict:
    p = item["properties"] if isinstance(item, dict) else item.properties
    platform = p.get("platform", "")
    return {
        "id": item["id"] if isinstance(item, dict) else item.id,
        "collection": item.get("collection") if isinstance(item, dict) else item.collection_id,
        "datetime": p.get("datetime") or p.get("start_datetime"),
        "date": (p.get("datetime") or p.get("start_datetime") or "")[:10],
        "platform": platform,
        "cloud": p.get("eo:cloud_cover"),
        "baseline": p.get("s2:processing_baseline"),
        "sun_zenith": p.get("s2:mean_solar_zenith") if "s2:mean_solar_zenith" in p else (90 - p["view:sun_elevation"] if "view:sun_elevation" in p else None),
        "sun_azimuth": p.get("s2:mean_solar_azimuth", p.get("view:sun_azimuth")),
        "tile": p.get("s2:mgrs_tile") or p.get("landsat:wrs_path"),
        "orbit": p.get("sat:relative_orbit") or p.get("sat:orbit_state"),
        "level": p.get("processing:level") or p.get("s2:product_type") or p.get("landsat:collection_category"),
    }


def search(collection: str, bbox: tuple[float, float, float, float], window: str, max_cloud: float | None = None, limit: int = 200) -> list[dict]:
    """T-01. Returns unsigned STAC items as dicts, newest first."""
    query = {}
    if max_cloud is not None and COLLECTIONS[collection].cloud:
        query["eo:cloud_cover"] = {"lt": max_cloud}

    def run():
        return [i.to_dict() for i in _client().search(collections=[collection], bbox=bbox, datetime=window, query=query or None, max_items=limit).items()]

    items = _with_retry(run, f"searching {COLLECTIONS[collection].title}")
    return sorted(items, key=lambda it: it["properties"].get("datetime") or it["properties"].get("start_datetime") or "", reverse=True)


def dedupe(items: list[dict]) -> list[dict]:
    """A provider may list one acquisition twice (original and reprocessed). Keep the latest
    processing of each tile and time, so a day is never mosaicked from two versions of itself."""
    best: dict[tuple, dict] = {}
    for it in items:
        p = it["properties"]
        key = (p.get("s2:mgrs_tile") or p.get("landsat:wrs_path") or it.get("bbox") and tuple(round(x, 2) for x in it["bbox"]), p.get("datetime") or p.get("start_datetime"), p.get("platform"))
        rank = (str(p.get("s2:processing_baseline") or ""), it["id"])
        if key not in best or rank > (str(best[key]["properties"].get("s2:processing_baseline") or ""), best[key]["id"]):
            best[key] = it
    return [it for it in items if any(it is b for b in best.values())]


def group_by_day(items: list) -> dict[str, list]:
    out: dict[str, list] = {}
    for it in dedupe(items):
        p = it["properties"]
        out.setdefault((p.get("datetime") or p.get("start_datetime"))[:10], []).append(it)
    return out


def valid_scl(scl: np.ndarray) -> np.ndarray:
    """Valid surface readings. Pixels outside the scene's footprint are NaN (or 0) and are not
    valid: a day whose tiles cover only part of the Region must not score as clear."""
    return np.isfinite(scl) & ~np.isin(scl, [0, 1, 3, 8, 9, 10, 11])


def window_centre(window: str) -> date:
    a, b = window.split("/")
    da, db = date.fromisoformat(a[:10]), date.fromisoformat(b[:10])
    return da + (db - da) / 2


def load(items: list, grid: Grid, assets: list[str], resampling: dict[str, str] | None = None) -> dict[str, np.ndarray]:
    """T-04/T-05: read the Region window of `assets` from `items` onto `grid`, mosaicking same-day
    tiles. Reflectance is bilinear, classes nearest (ICU-VIS-001 §9.2)."""
    import odc.stac
    from odc.geo.geobox import GeoBox

    gb = GeoBox((grid.height, grid.width), grid.affine, grid.crs)

    def run():
        ds = odc.stac.load(_items(items), bands=assets, geobox=gb, groupby="solar_day", resampling=resampling or "bilinear", chunks=None, fail_on_error=True)
        return {a: ds[a].values[0] if ds[a].ndim == 3 else ds[a].values for a in assets}

    return _with_retry(run, "reading imagery")


def best_day(items: list, grid: Grid, region_mask: np.ndarray, window: str, scl_asset: str | None, candidates: int = 4) -> tuple[str, list, dict]:
    """T-02: the day with the most valid (cloud-free) coverage of the Region, ties broken by
    closeness to the window centre. Valid coverage is measured on the classification layer at a
    coarse resolution, so choosing costs little."""
    days = group_by_day(items)
    if not days:
        raise EngineError("no_scene", "No scene found in this window.")
    centre = window_centre(window)

    def scene_cloud(day):
        cl = [it["properties"].get("eo:cloud_cover", 0) or 0 for it in days[day]]
        return sum(cl) / len(cl)

    ranked = sorted(days, key=lambda d: (scene_cloud(d), abs((date.fromisoformat(d) - centre).days)))[:candidates]
    scores: dict[str, float] = {}
    if scl_asset and len(ranked) > 1:
        coarse = Grid(grid.crs, (grid.transform[0] * 6, grid.transform[1], grid.transform[2], grid.transform[3], grid.transform[4] * 6, grid.transform[5]), max(1, grid.width // 6), max(1, grid.height // 6), grid.resolution * 6)
        rm = region_mask[::6, ::6][: coarse.height, : coarse.width]
        for d in ranked:
            try:
                scl = load(days[d], coarse, [scl_asset], resampling="nearest")[scl_asset]
                scl = scl[: rm.shape[0], : rm.shape[1]]
                ok = valid_scl(scl) & rm[: scl.shape[0], : scl.shape[1]]
                scores[d] = float(ok.sum() / max(rm.sum(), 1))
            except EngineError:
                raise
            except Exception as e:  # noqa: BLE001
                log.warning("could not score %s: %s", d, e)
                scores[d] = 0.0
        best = max(ranked, key=lambda d: (round(scores[d], 3), -abs((date.fromisoformat(d) - centre).days)))
    else:
        best = ranked[0]
        scores[best] = 1.0 - scene_cloud(best) / 100
    return best, days[best], {"candidates": [{"date": d, "valid_share": scores.get(d), "cloud": scene_cloud(d)} for d in ranked]}


def parse_dt(s: str) -> datetime:
    return datetime.fromisoformat(s)
