"""icurus-seed-nomenclature: loads the IAU lunar nomenclature (USGS Gazetteer of Planetary
Nomenclature, centre points) into the reference store for the selenographic resolver (G-17:
a JSON reference file instead of a PostGIS table). The download URL is "verify at build"."""

from __future__ import annotations

import io
import json
import tempfile
import zipfile

import httpx

from icurus.core.storage import store
from icurus.understand.resolve import NOMENCLATURE_KEY

URL = "https://asc-planetarynames-data.s3.us-west-2.amazonaws.com/MOON_nomenclature_center_pts.zip"


def rows_from_records(records: list[dict]) -> list[dict]:
    out = []
    for r in records:
        name = r.get("clean_name") or r.get("name")
        if not name:
            continue
        lon = float(r.get("center_lon", 0))
        out.append({"name": name, "lat": float(r.get("center_lat", 0)), "lon": round(lon - 360 if lon > 180 else lon, 6), "diameter_km": float(r["diameter"]) if r.get("diameter") not in (None, "") else None, "type": r.get("type", "")})
    return out


def main() -> None:
    import pyogrio

    r = httpx.get(URL, timeout=120, follow_redirects=True)
    r.raise_for_status()
    with tempfile.TemporaryDirectory() as d, zipfile.ZipFile(io.BytesIO(r.content)) as z:
        z.extractall(d)
        shp = next(n for n in z.namelist() if n.endswith(".shp"))
        df = pyogrio.read_dataframe(f"{d}/{shp}", read_geometry=False)
    rows = rows_from_records([{k.lower(): v for k, v in rec.items()} for rec in df.to_dict("records")])
    store().put_bytes(NOMENCLATURE_KEY, json.dumps(rows).encode())
    print(f"{len(rows)} lunar features loaded")


if __name__ == "__main__":
    main()
