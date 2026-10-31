"""Copernicus Marine (CMEMS) connectors (spec p. 47): sea surface temperature, sea level anomaly,
chlorophyll and the ocean physics forecast, through `copernicusmarine.open_dataset` on a box
around the target. Credentials come from ICURUS_COPERNICUS_MARINE_USERNAME and _PASSWORD; without
them the connectors fail with "credentials_missing" and the capability counts as unavailable.

Dataset ids are "chosen with cm.describe() at build time" (p. 47; G-38). The SDK call is blocking,
so it runs in a thread; tests replace `open_dataset` with a function that returns an xarray
Dataset. Values are never formatted here.
"""

from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from icurus.core.config import settings
from icurus.data import base
from icurus.data.base import Connector, RateLimit, is_recent, ttl_for
from icurus.engine.errors import EngineError

LICENCE = "Copernicus Marine Service licence (free, registration required)"
ATTRIBUTION = "Generated using E.U. Copernicus Marine Service Information"
RATE = RateLimit(per_minute=4, per_hour=100, per_day=400)
POINT_BUFFER_DEG = 1.0  # a box of 2 degrees around a point target


@dataclass(frozen=True)
class Product:
    dataset_id: str
    variable: str
    unit: str
    measurand: str
    depth: bool = False


PRODUCTS = {
    "data.cmems.sst": Product("METOFFICE-GLO-SST-L4-NRT-OBS-SST-V2", "analysed_sst", "degC", "temperature"),
    "data.cmems.sea_level": Product("cmems_obs-sl_glo_phy-ssh_nrt_allsat-l4-duacs-0.125deg_P1D", "sla", "m", "sea_level"),
    "data.cmems.chlorophyll": Product("cmems_obs-oc_glo_bgc-plankton_nrt_l4-gapfree-multi-4km_P1D", "CHL", "mg/m^3", "chlorophyll"),
    "data.cmems.physics_forecast": Product("cmems_mod_glo_phy-thetao_anfc_0.083deg_P1D-m", "thetao", "degC", "temperature", depth=True),
}


def open_dataset(**kw: Any):
    """The SDK call (replaced in tests)."""
    try:
        import copernicusmarine as cm
    except ImportError as e:  # the "marine" extra is not installed
        raise EngineError("dependency_missing", "Copernicus Marine needs the copernicusmarine package (backend extra 'marine').") from e
    return cm.open_dataset(**kw)


def bbox(target: dict | None) -> tuple[float, float, float, float]:
    """(west, south, east, north) of the target; a point gets a small box."""
    from shapely.geometry import shape

    g = (target or {}).get("geometry")
    if not g:
        from icurus.data.geo import point_of

        lat, lon = point_of(target)  # raises invalid_input without a position
        g = {"type": "Point", "coordinates": [lon, lat]}
    s = shape(g)
    if s.geom_type == "Point":
        return s.x - POINT_BUFFER_DEG, s.y - POINT_BUFFER_DEG, s.x + POINT_BUFFER_DEG, s.y + POINT_BUFFER_DEG
    return s.bounds


def to_grid(ds, p: Product) -> dict[str, Any]:
    """An xarray Dataset as a gridded field: times, lats, lons (and depths), values with None."""
    import numpy as np

    da = ds[p.variable]
    lat = "latitude" if "latitude" in da.dims else "lat"
    lon = "longitude" if "longitude" in da.dims else "lon"
    raw = da.values.astype(float)
    if p.unit == "degC" and str(da.attrs.get("units", "")).lower() in ("k", "kelvin"):
        raw = raw - 273.15
    out = {
        "times": [str(t)[:19] + "Z" for t in np.datetime_as_string(ds["time"].values, unit="s")],
        "lats": ds[lat].values.astype(float).tolist(),
        "lons": ds[lon].values.astype(float).tolist(),
        "values": np.where(np.isfinite(raw), raw, np.nan).tolist(),
        "unit": p.unit,
        "measurand": p.measurand,
        "dataset_id": p.dataset_id,
    }
    out["values"] = _nan_to_none(out["values"])
    if p.depth:
        out["depths"] = ds["depth"].values.astype(float).tolist()
    return out


def _nan_to_none(v):
    if isinstance(v, list):
        return [_nan_to_none(x) for x in v]
    return None if isinstance(v, float) and math.isnan(v) else v


class Cmems(Connector):
    licence = LICENCE
    attribution = ATTRIBUTION
    rate = RATE
    rate_group = "cmems"

    def __init__(self, cid: str) -> None:
        self.id = cid
        self.product = PRODUCTS[cid]
        self.produces = "gridded_field_4d" if self.product.depth else "gridded_field_3d"
        self.ttl_kind = "forecast" if self.product.depth else "archive"

    def ttl(self, iv, params):
        if self.product.depth:
            return ttl_for("forecast")
        return ttl_for("recent") if iv is None or is_recent(iv.end) else ttl_for("archive")

    async def fetch(self, target, iv, params):
        s = settings()
        if not (s.copernicus_marine_username and s.copernicus_marine_password):
            raise EngineError("credentials_missing", "Copernicus Marine is not configured on this deployment.")
        west, south, east, north = bbox(target)
        end = iv.end - timedelta(seconds=1) if iv else base.now()
        start = iv.start if iv else end - timedelta(days=7)
        kw: dict[str, Any] = {
            "dataset_id": self.product.dataset_id,
            "variables": [self.product.variable],
            "minimum_longitude": west,
            "maximum_longitude": east,
            "minimum_latitude": south,
            "maximum_latitude": north,
            "start_datetime": start.strftime("%Y-%m-%dT%H:%M:%S"),
            "end_datetime": end.strftime("%Y-%m-%dT%H:%M:%S"),
            "username": s.copernicus_marine_username,
            "password": s.copernicus_marine_password,
        }
        if self.product.depth:
            kw |= {"minimum_depth": float(params.get("min_depth", 0)), "maximum_depth": float(params.get("max_depth", 1))}
        try:
            ds = await asyncio.to_thread(open_dataset, **kw)
        except EngineError:
            raise
        except Exception as e:
            raise EngineError("input_unavailable", f"Copernicus Marine did not return {self.product.dataset_id}: {type(e).__name__}") from e
        return to_grid(ds, self.product)


CMEMS = [Cmems(cid) for cid in PRODUCTS]
