"""Writing Result outputs as Cloud-Optimised GeoTIFFs in object storage (T-31), and the colour
maps the tile server applies. Colour maps here are working values until ICU-DS-001 fixes them."""

from __future__ import annotations

import io

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.io import MemoryFile

from icurus.engine.geo import Grid

# class rasters: value -> RGBA
CLASS_MAPS = {
    # after-checks change map: 1 change after checks, 2 explained by checks, 3 opposite change
    # the opposite change is context, not the measure: a faint tint so it never drowns the result
    "change": {1: (215, 35, 35, 240), 2: (245, 170, 60, 220), 3: (40, 150, 90, 55)},
    "change_increase": {1: (30, 110, 220, 240), 2: (245, 170, 60, 220), 3: (150, 120, 90, 55)},
    "mask": {1: (250, 200, 30, 170)},
    "excluded": {1: (120, 120, 130, 150)},
}


def write_cog(store, key: str, grid: Grid, arrays: np.ndarray, dtype: str, nodata=None, resampling: str = "nearest") -> str:
    """`arrays`: (H, W) or (bands, H, W). Returns the key."""
    data = arrays if arrays.ndim == 3 else arrays[None]
    profile = {
        "driver": "GTiff",
        "height": grid.height,
        "width": grid.width,
        "count": data.shape[0],
        "dtype": dtype,
        "crs": grid.crs,
        "transform": grid.affine,
        "tiled": True,
        "blockxsize": 256,
        "blockysize": 256,
        "compress": "deflate",
        "interleave": "pixel",
    }
    if nodata is not None:
        profile["nodata"] = nodata
    with MemoryFile() as mem:
        with mem.open(**profile) as dst:
            dst.write(data.astype(dtype))
            factors = [f for f in (2, 4, 8, 16, 32) if min(grid.width, grid.height) // f >= 128]
            if factors:
                dst.build_overviews(factors, Resampling[resampling])
                dst.update_tags(ns="rio_overview", resampling=resampling)
        # copy into a COG layout (overviews before data)
        with mem.open() as src:
            out = io.BytesIO()
            prof = src.profile.copy()
            prof.update(driver="COG", compress="deflate", overview_resampling=resampling)
            prof.pop("tiled", None)
            prof.pop("blockxsize", None)
            prof.pop("blockysize", None)
            prof.pop("interleave", None)
            with MemoryFile() as mem2:
                with mem2.open(**prof) as dst2:
                    dst2.write(src.read())
                out.write(mem2.read())
    store.put_bytes(key, out.getvalue())
    return key


def true_colour(stack: dict[str, np.ndarray]) -> np.ndarray:
    """RGB uint8 from reflectance (0..1), a fixed stretch so both dates compare fairly."""
    rgb = np.stack([stack["red"], stack["green"], stack["blue"]])
    with np.errstate(invalid="ignore"):
        out = np.clip(rgb / 0.25, 0, 1) ** (1 / 1.6) * 254 + 1
    out = np.where(np.isfinite(out), out, 0)
    return out.astype("uint8")


def read_info(path: str) -> dict:
    with rasterio.open(path) as src:
        return {"crs": str(src.crs), "bounds": list(src.bounds), "count": src.count, "dtype": src.dtypes[0], "width": src.width, "height": src.height}
