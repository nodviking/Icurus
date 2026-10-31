"""Raster I/O for Terra: read optical stacks from STAC or GeoTIFF, clip to the area of interest, resample
20 m bands onto the 10 m grid, compute true pixel areas, write Cloud Optimised GeoTIFFs."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from icurus_worker.errors import invalid, unavailable_input

PC_STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
# Sentinel-2 L2A scene classification: 3 cloud shadow, 8 cloud medium, 9 cloud high, 10 thin cirrus
SCL_CLOUD = (3, 8, 9, 10)
MAX_AOI_KM2 = 2500.0


@dataclass
class Stack:
    data: np.ndarray  # (bands, H, W) float32 surface reflectance, 0..1
    valid: np.ndarray  # (H, W) bool: inside the AOI and not nodata
    crs: Any
    transform: Any
    cloud: np.ndarray | None = None  # (H, W) bool, when a cloud mask exists
    meta: dict[str, Any] = field(default_factory=dict)


def _geom(aoi: dict[str, Any]):
    from shapely.geometry import shape

    g = aoi.get("geometry", aoi) if aoi.get("type") == "Feature" else aoi
    geom = shape(g)
    if not geom.is_valid or geom.is_empty:
        raise invalid("The area of interest is not a valid polygon.")
    return geom


def geodesic_area_km2(aoi: dict[str, Any]) -> float:
    from pyproj import Geod

    return abs(Geod(ellps="WGS84").geometry_area_perimeter(_geom(aoi))[0]) / 1e6


def centroid_lonlat(aoi: dict[str, Any]) -> tuple[float, float]:
    c = _geom(aoi).centroid
    return float(c.x), float(c.y)


def _aoi_window(src, aoi: dict[str, Any]):
    from rasterio.warp import transform_geom
    from rasterio.windows import from_bounds
    from shapely.geometry import shape

    g = shape(transform_geom("EPSG:4326", src.crs, _geom(aoi).__geo_interface__))
    win = from_bounds(*g.bounds, transform=src.transform).round_offsets().round_lengths()
    win = win.intersection(from_bounds(*src.bounds, transform=src.transform))
    return win, g


def _aoi_mask(geom_in_crs, transform, shape_hw) -> np.ndarray:
    from rasterio.features import geometry_mask

    return geometry_mask([geom_in_crs.__geo_interface__], out_shape=shape_hw, transform=transform, invert=True)


def read_stac(source: dict[str, Any], aoi: dict[str, Any] | None, ctx) -> Stack:
    """Read the listed assets (in model band order) of one or more STAC items over the AOI.

    Several items (adjacent tiles of one overpass) are mosaicked first-valid-wins on the grid of the first
    item's first asset. Sentinel-2 L2A digital numbers from processing baseline 04.00 on carry a -1000 offset
    (BOA_ADD_OFFSET) that is removed before scaling by 1e-4."""
    import pystac_client
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.vrt import WarpedVRT

    if aoi is None:
        raise invalid("A STAC input needs an 'aoi' polygon.")
    area = geodesic_area_km2(aoi)
    if area > MAX_AOI_KM2:
        raise invalid(f"The area of interest is {area:.0f} km2; the limit is {MAX_AOI_KM2:.0f} km2.")
    items_ids = source.get("items") or []
    assets = source.get("assets") or []
    if not items_ids or len(assets) != 6:
        raise invalid("A STAC input needs 'items' and exactly six 'assets' in the order Blue, Green, Red, "
                      "Narrow NIR, SWIR 1, SWIR 2.")
    catalog = source.get("catalog", "planetary-computer")
    with ctx.timed("io_s"):
        if catalog == "planetary-computer":
            import planetary_computer

            client = pystac_client.Client.open(PC_STAC, modifier=planetary_computer.sign_inplace)
        else:
            client = pystac_client.Client.open(catalog)
        search = client.search(ids=items_ids, collections=[source["collection"]] if source.get("collection") else None)
        items = list(search.items())
    if not items:
        raise unavailable_input("None of the STAC items were found.", {"items": items_ids})
    items.sort(key=lambda it: items_ids.index(it.id) if it.id in items_ids else 999)

    ref_href = items[0].assets[assets[0]].href
    with rasterio.open(ref_href) as ref:
        win, geom = _aoi_window(ref, aoi)
        if win.width < 1 or win.height < 1:
            raise invalid("The area of interest does not overlap the first STAC item.")
        transform = ref.window_transform(win)
        crs = ref.crs
        h, w = int(win.height), int(win.width)
    data = np.zeros((6, h, w), np.float32)
    filled = np.zeros((h, w), bool)
    cloud = None
    meta: dict[str, Any] = {"items": [], "assets": assets, "catalog": catalog}
    for n, item in enumerate(items):
        ctx.progress(0.05 + 0.25 * n / len(items), f"reading {item.id}")
        props = item.properties
        baseline = str(props.get("s2:processing_baseline", "0"))
        offset = 1000.0 if item.collection_id == "sentinel-2-l2a" and _baseline_ge(baseline, "04.00") else 0.0
        bands = np.zeros((6, h, w), np.float32)
        nodata = np.zeros((h, w), bool)
        with ctx.timed("io_s"):
            for b, key in enumerate(assets):
                if key not in item.assets:
                    raise unavailable_input(f"Item {item.id} has no asset {key!r}.")
                with rasterio.open(item.assets[key].href) as src:
                    with WarpedVRT(src, crs=crs, transform=transform, width=w, height=h,
                                   resampling=Resampling.bilinear, src_nodata=src.nodata or 0, nodata=0) as vrt:
                        arr = vrt.read(1).astype(np.float32)
                nodata |= arr == 0
                bands[b] = np.clip((arr - offset) / 10000.0, 0, 1.5)
            if "SCL" in item.assets:
                with rasterio.open(item.assets["SCL"].href) as src:
                    with WarpedVRT(src, crs=crs, transform=transform, width=w, height=h,
                                   resampling=Resampling.nearest) as vrt:
                        scl = vrt.read(1)
                c = np.isin(scl, SCL_CLOUD)
                cloud = c if cloud is None else np.where(filled, cloud, c)
        take = ~nodata & ~filled
        data[:, take] = bands[:, take]
        filled |= take
        dt = props.get("datetime")
        meta["items"].append({"id": item.id, "collection": item.collection_id, "datetime": dt,
                              "processing_baseline": baseline, "offset_removed": offset,
                              "cloud_cover_scene": props.get("eo:cloud_cover")})
    inside = _aoi_mask(geom, transform, (h, w))
    meta.update(datetime=meta["items"][0]["datetime"], crs=str(crs), resolution_m=abs(transform.a))
    return Stack(data, inside & filled, crs, transform, cloud, meta)


def _baseline_ge(a: str, b: str) -> bool:
    try:
        return tuple(int(x) for x in a.split(".")) >= tuple(int(x) for x in b.split("."))
    except ValueError:
        return False


def read_file(path: Path, band_indices: list[int] | None, aoi: dict[str, Any] | None, scale: float | None) -> Stack:
    """A local multi-band GeoTIFF. ``band_indices`` are zero-based; defaults: 6 bands -> all, 13 bands
    (Sentinel-2 L1C as in Sen1Floods11) -> [1, 2, 3, 8, 11, 12], as in the model repo's inference.py."""
    import rasterio
    from rasterio.windows import Window

    with rasterio.open(path) as src:
        n = src.count
        if band_indices is None:
            band_indices = list(range(6)) if n == 6 else [1, 2, 3, 8, 11, 12] if n == 13 else None
        if band_indices is None or len(band_indices) != 6 or max(band_indices) >= n:
            raise invalid(f"Pick six bands with params.band_indices (file has {n} bands).")
        if aoi is not None:
            win, geom = _aoi_window(src, aoi)
        else:
            win, geom = Window(0, 0, src.width, src.height), None
        arr = src.read([i + 1 for i in band_indices], window=win).astype(np.float32)
        transform, crs, nodata_val = src.window_transform(win), src.crs, src.nodata
        tags = src.tags()
    nodata = np.all(arr == (nodata_val if nodata_val is not None else -9999), axis=0) | ~np.isfinite(arr).all(0)
    if scale is None:
        scale = 1e-4 if np.nanmean(arr[:, ~nodata]) > 1 else 1.0  # inference.py: "if input_data.mean() > 1: / 10000"
    data = np.where(np.isfinite(arr), arr * scale, 0).astype(np.float32)
    valid = ~nodata
    if geom is not None:
        valid &= _aoi_mask(geom, transform, valid.shape)
    meta = {"file": path.name, "band_indices": band_indices, "scale": scale, "crs": str(crs) if crs else None,
            "resolution_m": abs(transform.a) if crs and crs.is_projected else None, "tags": dict(list(tags.items())[:10]),
            "datetime": _date_from_name(path.name)}
    return Stack(data, valid, crs, transform, None, meta)


def _date_from_name(name: str) -> str | None:
    """HLS names carry YYYYDDD (e.g. 2018190); used for the temporal embedding of TL models."""
    import re

    m = re.search(r"\.(\d{4})(\d{3})\.", name) or re.search(r"_(\d{4})(\d{3})_", name)
    if m:
        y, d = int(m.group(1)), int(m.group(2))
        if 1 <= d <= 366:
            return datetime.strptime(f"{y} {d}", "%Y %j").strftime("%Y-%m-%dT00:00:00Z")
    return None


def pixel_area_m2(crs, transform, shape_hw: tuple[int, int]) -> np.ndarray:
    """True area of each pixel. Projected grids: |a*e| divided by the projection's areal scale factor at
    each row's centre (UTM distorts area by up to ~0.2%). Geographic grids: spherical-zone formula."""
    h, w = shape_hw
    if crs is None:
        raise invalid("The raster has no coordinate reference system, so areas cannot be computed.")
    if crs.is_geographic:
        r = 6371008.8
        lat_top = transform.f + np.arange(h) * transform.e
        lat_bot = lat_top + transform.e
        dlon = math.radians(abs(transform.a))
        row = r * r * dlon * np.abs(np.sin(np.radians(lat_top)) - np.sin(np.radians(lat_bot)))
        return np.repeat(row[:, None], w, axis=1).astype(np.float64)
    from pyproj import CRS, Proj, Transformer

    base = abs(transform.a * transform.e)
    to_ll = Transformer.from_crs(CRS.from_user_input(crs.to_wkt()), "EPSG:4326", always_xy=True)
    proj = Proj(CRS.from_user_input(crs.to_wkt()))
    rows = np.arange(h) + 0.5
    xs = np.full_like(rows, transform.c + transform.a * w / 2)
    ys = transform.f + transform.e * rows
    lon, lat = to_ll.transform(xs, ys)
    try:
        scale = np.asarray(proj.get_factors(lon, lat).areal_scale, dtype=np.float64)
        scale = np.where(np.isfinite(scale) & (scale > 0), scale, 1.0)
    except Exception:
        scale = np.ones_like(rows)
    return np.repeat((base / scale)[:, None], w, axis=1)


def write_cog(path: Path, array: np.ndarray, crs, transform, nodata=None) -> Path:
    import rasterio

    arr = array if array.ndim == 3 else array[None]
    profile = {"driver": "GTiff", "height": arr.shape[1], "width": arr.shape[2], "count": arr.shape[0],
               "dtype": arr.dtype.name, "crs": crs, "transform": transform, "nodata": nodata, "compress": "deflate",
               "tiled": True, "blockxsize": 256, "blockysize": 256, "BIGTIFF": "IF_SAFER"}
    try:
        from rasterio.drivers import raster_driver_extensions  # noqa: F401
        profile["driver"] = "COG"
        for k in ("tiled", "blockxsize", "blockysize"):
            profile.pop(k)
        profile["blocksize"] = 256
        with rasterio.open(path, "w", **profile) as dst:
            dst.write(arr)
    except Exception:
        profile.update(driver="GTiff", tiled=True, blockxsize=256, blockysize=256)
        profile.pop("blocksize", None)
        with rasterio.open(path, "w", **profile) as dst:
            dst.write(arr)
    return path
