"""Astronomy connectors (spec p. 42 and p. 47): SIMBAD names through CDS Sesame, Gaia DR3 and the
NASA Exoplanet Archive through their TAP services, Legacy Survey colour cutouts, and the Galaxy Zoo
DESI catalogue from a reference Parquet file (G-39: the spec names astroquery; the same services
over plain HTTP need no new dependency and run on recorded responses in tests).
"""

from __future__ import annotations

import hashlib
import io
import math
from typing import Any

from icurus.core.storage import store
from icurus.data.base import Connector, RateLimit, ttl_for
from icurus.data.http import client
from icurus.engine.errors import EngineError

GAIA_TAP = "https://gea.esac.esa.int/tap-server/tap/sync"
EXOPLANET_TAP = "https://exoplanetarchive.ipac.caltech.edu/TAP/sync"
LEGACY_CUTOUT = "https://www.legacysurvey.org/viewer/cutout.jpg"
GZDESI_KEY = "reference/gzdesi/catalogue.parquet"
# the pixel scale of the Galaxy Zoo DESI images (Walmsley et al. 2023): 0.262 arcsec, 424 px ("verify at build")
CUTOUT_PIXSCALE = 0.262
CUTOUT_SIZE = 424


def sky_position(target: dict | None) -> tuple[float, float]:
    c = (target or {}).get("coordinates") or {}
    if "ra_deg" in c and "dec_deg" in c:
        return float(c["ra_deg"]), float(c["dec_deg"])
    raise EngineError("invalid_input", "This source needs a sky position (a resolved object name or coordinates).")


async def _get(url: str, params: dict, what: str):
    async with client(timeout=60) as http:
        r = await http.get(url, params=params)
    if r.status_code >= 400:
        raise EngineError("input_unavailable", f"{what} answered {r.status_code}.")
    return r


class SimbadResolve(Connector):
    """A star or galaxy name as a sky position (CDS Sesame over SIMBAD, NED and VizieR)."""

    id = "data.simbad.resolve"
    produces = "target"
    licence = "SIMBAD (CDS, Strasbourg) terms of use"
    attribution = "This research has made use of the SIMBAD database, CDS, Strasbourg"
    rate = RateLimit(per_minute=60)
    ttl_kind = "static"

    async def fetch(self, target, iv, params):
        from icurus.understand.resolve import Resolved, resolve_sky
        from icurus.understand.schema import Target

        text = params.get("name") or (target or {}).get("text") or (target or {}).get("name")
        if not text:
            raise EngineError("invalid_input", "Name an object to resolve.")
        r = await resolve_sky(Target(text=text, frame="sky_icrs", role="subject"))
        if not isinstance(r, Resolved):
            raise EngineError("input_unavailable", r.reason)
        return {"name": r.name, "frame": "sky_icrs", "coordinates": r.coordinates, "source": r.source}


class GaiaSource(Connector):
    """The nearest Gaia DR3 sources to a position: astrometry and G-band photometry."""

    id = "data.gaia.source"
    produces = "astrometry_record"
    licence = "ESA/Gaia/DPAC, CC BY-SA 3.0 IGO"
    attribution = "This work has made use of data from the European Space Agency mission Gaia, processed by DPAC"
    rate = RateLimit(per_minute=30)
    ttl_kind = "archive"
    COLUMNS = ("source_id", "ra", "dec", "parallax", "parallax_error", "pmra", "pmdec", "phot_g_mean_mag", "bp_rp", "radial_velocity")

    async def fetch(self, target, iv, params):
        ra, dec = sky_position(target)
        radius_deg = float(params.get("radius_arcsec", 5)) / 3600
        q = (
            f"SELECT TOP {int(params.get('limit', 5))} {', '.join(self.COLUMNS)}, DISTANCE(POINT({ra}, {dec}), POINT(ra, dec)) AS dist "
            f"FROM gaiadr3.gaia_source WHERE 1 = CONTAINS(POINT(ra, dec), CIRCLE({ra}, {dec}, {radius_deg})) ORDER BY dist"
        )
        d = (await _get(GAIA_TAP, {"REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "json", "QUERY": q}, "The Gaia archive")).json()
        names = [m["name"] for m in d.get("metadata", [])]
        rows = [dict(zip(names, row, strict=False)) for row in d.get("data", [])]
        for r in rows:
            r["separation_arcsec"] = r.pop("dist") * 3600 if r.get("dist") is not None else None
            r["source_id"] = str(r["source_id"])
        return {"sources": rows, "ra": ra, "dec": dec, "release": "Gaia DR3", "units": {"ra": "deg", "dec": "deg", "parallax": "mas", "pmra": "mas/yr", "pmdec": "mas/yr", "phot_g_mean_mag": "mag", "radial_velocity": "km/s"}}


class ExoplanetArchive(Connector):
    """Confirmed planets from the Planetary Systems Composite table, all or around a host."""

    id = "data.exoplanet_archive"
    produces = "object_list"
    licence = "NASA Exoplanet Archive (public)"
    attribution = "This research has made use of the NASA Exoplanet Archive, operated by Caltech under contract with NASA"
    rate = RateLimit(per_minute=30)
    ttl_kind = "archive"
    COLUMNS = "pl_name,hostname,pl_orbper,pl_rade,pl_bmasse,pl_eqt,disc_year,discoverymethod,sy_dist,ra,dec"

    def ttl(self, iv, params):
        return ttl_for("forecast")  # the archive changes as planets are confirmed

    async def fetch(self, target, iv, params):
        where = []
        if host := params.get("hostname"):
            where.append("hostname = '" + str(host).replace("'", "''") + "'")
        elif target and (target.get("coordinates") or {}).get("ra_deg") is not None:
            ra, dec = sky_position(target)
            where.append(f"contains(point('icrs', ra, dec), circle('icrs', {ra}, {dec}, {float(params.get('radius_arcsec', 30)) / 3600})) = 1")
        if method := params.get("discoverymethod"):
            where.append("discoverymethod = '" + str(method).replace("'", "''") + "'")
        q = f"select {self.COLUMNS} from pscomppars" + (" where " + " and ".join(where) if where else "")
        rows = (await _get(EXOPLANET_TAP, {"query": q, "format": "json"}, "The NASA Exoplanet Archive")).json()
        return {"objects": rows, "count": len(rows), "units": {"pl_orbper": "d", "pl_rade": "R_earth", "pl_bmasse": "M_earth", "pl_eqt": "K", "sy_dist": "pc"}}


class LegacySurveyCutout(Connector):
    """A colour image of the sky around a position, at the Galaxy Zoo DESI pixel scale."""

    id = "data.legacysurvey.cutout"
    produces = "galaxy_cutout"
    licence = "Legacy Surveys data policy (attribution)"
    attribution = "Image from the DESI Legacy Imaging Surveys (legacysurvey.org)"
    rate = RateLimit(per_minute=30)
    ttl_kind = "static"

    async def fetch(self, target, iv, params):
        ra, dec = sky_position(target)
        size, pix, layer = int(params.get("size", CUTOUT_SIZE)), float(params.get("pixscale", CUTOUT_PIXSCALE)), params.get("layer", "ls-dr10")
        r = await _get(LEGACY_CUTOUT, {"ra": ra, "dec": dec, "layer": layer, "pixscale": pix, "size": size}, "The Legacy Survey viewer")
        if not r.content[:3] == b"\xff\xd8\xff":
            raise EngineError("input_unavailable", "The Legacy Survey viewer did not return an image.")
        key = f"cache/cutouts/{hashlib.sha256(f'{ra:.6f},{dec:.6f},{size},{pix},{layer}'.encode()).hexdigest()[:24]}.jpg"
        store().put_bytes(key, r.content)
        blank = _blank(r.content)
        return {"image_key": key, "format": "jpeg", "ra": ra, "dec": dec, "size_px": size, "pixscale_arcsec": pix, "layer": layer, "field_arcsec": size * pix, "footprint": not blank}


def _blank(jpeg: bytes) -> bool:
    """Outside the survey footprint the viewer returns a black image."""
    from PIL import Image

    im = Image.open(io.BytesIO(jpeg)).convert("L")
    return max(im.getextrema()) < 8


class GzDesiLookup(Connector):
    """Published Galaxy Zoo DESI morphology for the galaxy nearest a position (within 3 arcsec)."""

    id = "data.gzdesi.lookup"
    produces = "morphology_vector"
    licence = "CC BY 4.0 (Galaxy Zoo DESI, verify at build)"
    attribution = "Galaxy Zoo DESI (Walmsley et al. 2023)"
    rate = RateLimit(per_minute=600)
    ttl_kind = "static"

    async def fetch(self, target, iv, params):
        import asyncio

        ra, dec = sky_position(target)
        if not store().exists(GZDESI_KEY):
            raise EngineError("input_unavailable", "The Galaxy Zoo DESI catalogue is not loaded (run icurus-seed-gzdesi).")
        return await asyncio.to_thread(match_gzdesi, ra, dec, float(params.get("radius_arcsec", 3)))


def match_gzdesi(ra: float, dec: float, radius_arcsec: float) -> dict[str, Any]:
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    t = pq.read_table(io.BytesIO(store().get_bytes(GZDESI_KEY)))
    r = radius_arcsec / 3600
    near = t.filter(pc.and_(pc.greater_equal(t["dec"], dec - r), pc.less_equal(t["dec"], dec + r)))
    best, best_sep = None, None
    for row in near.to_pylist():
        sep = angular_sep_deg(ra, dec, row["ra"], row["dec"]) * 3600
        if sep <= radius_arcsec and (best_sep is None or sep < best_sep):
            best, best_sep = row, sep
    if best is None:
        raise EngineError("input_unavailable", f"No Galaxy Zoo DESI galaxy within {radius_arcsec:g} arcsec of this position.")
    fractions = {k.removesuffix("_fraction"): v for k, v in best.items() if k.endswith("_fraction") and v is not None}
    return {"id": str(best.get("dr8_id") or best.get("id") or ""), "ra": best["ra"], "dec": best["dec"], "separation_arcsec": best_sep, "fractions": fractions, "catalogue": "Galaxy Zoo DESI"}


def angular_sep_deg(ra1: float, dec1: float, ra2: float, dec2: float) -> float:
    r1, d1, r2, d2 = map(math.radians, (ra1, dec1, ra2, dec2))
    h = math.sin((d2 - d1) / 2) ** 2 + math.cos(d1) * math.cos(d2) * math.sin((r2 - r1) / 2) ** 2
    return math.degrees(2 * math.asin(min(1.0, math.sqrt(h))))
