"""Geometry and area. Areas are geodesic on the WGS84 ellipsoid (CC-8): a Region's area and the
sum of its pixels' areas are computed so they reconcile."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import shapely
from pyproj import CRS, Geod, Proj, Transformer
from rasterio.features import geometry_mask
from rasterio.transform import Affine, from_origin
from shapely.geometry import mapping, shape
from shapely.geometry.base import BaseGeometry

GEOD = Geod(ellps="WGS84")


def geodesic_area_km2(geom: dict | BaseGeometry) -> float:
    g = shape(geom) if isinstance(geom, dict) else geom
    area, _ = GEOD.geometry_area_perimeter(g)
    return abs(area) / 1e6


def utm_crs(lon: float, lat: float) -> CRS:
    zone = int(math.floor((lon + 180) / 6) % 60) + 1
    return CRS.from_epsg((32600 if lat >= 0 else 32700) + zone)


def to_crs(geom: BaseGeometry, src: CRS | str, dst: CRS | str) -> BaseGeometry:
    t = Transformer.from_crs(src, dst, always_xy=True)
    return shapely.transform(geom, lambda xy: np.column_stack(t.transform(xy[:, 0], xy[:, 1])))


def buffer_km(geom: dict, km: float) -> dict:
    """Buffers in the local UTM zone, so "5 km" means 5 km on the ground."""
    g = shape(geom)
    c = g.centroid
    crs = utm_crs(c.x, c.y)
    out = to_crs(to_crs(g, "EPSG:4326", crs).buffer(km * 1000, 64), crs, "EPSG:4326")
    return mapping(out)


def bbox(geom: dict) -> tuple[float, float, float, float]:
    return shape(geom).bounds


@dataclass(frozen=True)
class Grid:
    """The analysis grid every input is aligned onto (T-05)."""

    crs: str
    transform: tuple[float, ...]
    width: int
    height: int
    resolution: float

    @property
    def affine(self) -> Affine:
        return Affine(*self.transform[:6])

    @classmethod
    def for_region(cls, geom: dict, resolution: float = 10.0) -> Grid:
        g = shape(geom)
        crs = utm_crs(g.centroid.x, g.centroid.y)
        minx, miny, maxx, maxy = to_crs(g, "EPSG:4326", crs).bounds
        # snap to the resolution so grids are reproducible for the same Region (R-10)
        minx, miny = math.floor(minx / resolution) * resolution, math.floor(miny / resolution) * resolution
        maxx, maxy = math.ceil(maxx / resolution) * resolution, math.ceil(maxy / resolution) * resolution
        width, height = round((maxx - minx) / resolution), round((maxy - miny) / resolution)
        return cls(crs=crs.to_string(), transform=tuple(from_origin(minx, maxy, resolution, resolution))[:6], width=width, height=height, resolution=resolution)

    def region_mask(self, geom: dict) -> np.ndarray:
        """True inside the Region. Boundary pixels count by their centre point (CC-8)."""
        g = to_crs(shape(geom), "EPSG:4326", self.crs)
        return ~geometry_mask([mapping(g)], out_shape=(self.height, self.width), transform=self.affine, all_touched=False, invert=False)

    def pixel_area_km2(self) -> np.ndarray:
        """Geodesic area of every pixel: the projected area divided by the projection's areal scale."""
        cols = np.arange(self.width) + 0.5
        rows = np.arange(self.height) + 0.5
        a = self.affine
        xs = a.c + cols * a.a
        ys = a.f + rows * a.e
        # the areal scale varies smoothly; evaluate on a coarse lattice and interpolate
        step = max(1, min(self.width, self.height) // 32)
        cx, cy = xs[::step], ys[::step]
        X, Y = np.meshgrid(cx, cy)
        lon, lat = Transformer.from_crs(self.crs, "EPSG:4326", always_xy=True).transform(X, Y)
        scale = Proj(self.crs).get_factors(lon, lat).areal_scale
        # bilinear interpolation of the scale back to every pixel
        ri = np.interp(np.arange(self.height), np.arange(0, self.height, step)[: scale.shape[0]], np.arange(scale.shape[0]))
        ci = np.interp(np.arange(self.width), np.arange(0, self.width, step)[: scale.shape[1]], np.arange(scale.shape[1]))
        r0 = np.clip(np.floor(ri).astype(int), 0, scale.shape[0] - 1)
        c0 = np.clip(np.floor(ci).astype(int), 0, scale.shape[1] - 1)
        r1 = np.clip(r0 + 1, 0, scale.shape[0] - 1)
        c1 = np.clip(c0 + 1, 0, scale.shape[1] - 1)
        fr = (ri - r0)[:, None]
        fc = (ci - c0)[None, :]
        s = (scale[np.ix_(r0, c0)] * (1 - fr) * (1 - fc) + scale[np.ix_(r1, c0)] * fr * (1 - fc) + scale[np.ix_(r0, c1)] * (1 - fr) * fc + scale[np.ix_(r1, c1)] * fr * fc)
        return (abs(a.a * a.e) / s) / 1e6

    def to_dict(self) -> dict:
        return {"crs": self.crs, "transform": list(self.transform), "width": self.width, "height": self.height, "resolution": self.resolution}

    @classmethod
    def from_dict(cls, d: dict) -> Grid:
        return cls(crs=d["crs"], transform=tuple(d["transform"]), width=d["width"], height=d["height"], resolution=d["resolution"])
