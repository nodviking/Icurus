"""Seed scripts for the static catalogues (spec p. 21 and p. 42): the Robbins lunar crater
catalogue and Galaxy Zoo DESI, written to the reference store as Parquet with only the columns the
connectors read. Download URLs are "verify at build" and can be overridden with --url or a local
--file. Run once per deployment: icurus-seed-robbins, icurus-seed-gzdesi.
"""

from __future__ import annotations

import argparse
import io

from icurus.core.storage import store
from icurus.data.astro import GZDESI_KEY
from icurus.data.planetary import ROBBINS_KEY

ROBBINS_URL = "https://pdsimage2.wr.usgs.gov/Individual_Investigations/moon_lro.kaguya_multi_craterdatabase_robbins_2018/data/lunar_crater_database_robbins_2018.csv"
GZDESI_URL = "https://zenodo.org/records/8360385/files/gz_desi_deep_learning_catalog_friendly.parquet"


def robbins_table(df):
    """Robbins CSV columns: CRATER_ID, LAT_CIRC_IMG, LON_CIRC_IMG, DIAM_CIRC_IMG (km)."""
    import pyarrow as pa

    cols = {c.upper(): c for c in df.columns}
    return pa.table({
        "id": df[cols["CRATER_ID"]].astype(str),
        "lat": df[cols["LAT_CIRC_IMG"]].astype(float),
        "lon": df[cols["LON_CIRC_IMG"]].astype(float),
        "diameter_km": df[cols["DIAM_CIRC_IMG"]].astype(float),
    })


def gzdesi_table(df):
    """Keep the id, position and the vote fractions."""
    import pyarrow as pa

    keep = [c for c in df.columns if c in ("dr8_id", "id_str", "ra", "dec") or c.endswith("_fraction")]
    t = pa.Table.from_pandas(df[keep], preserve_index=False)
    return t.rename_columns(["dr8_id" if c == "id_str" else c for c in t.column_names])


def _write(key: str, table) -> None:
    import pyarrow.parquet as pq

    buf = io.BytesIO()
    pq.write_table(table.sort_by("dec" if "dec" in table.column_names else "lat"), buf, compression="zstd")
    store().put_bytes(key, buf.getvalue())
    print(f"wrote {table.num_rows} rows to {key}")


def _source(default: str):
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=default)
    ap.add_argument("--file")
    a = ap.parse_args()
    return a.file or a.url


def robbins() -> None:
    import pandas as pd

    _write(ROBBINS_KEY, robbins_table(pd.read_csv(_source(ROBBINS_URL))))


def gzdesi() -> None:
    import pandas as pd

    _write(GZDESI_KEY, gzdesi_table(pd.read_parquet(_source(GZDESI_URL))))
