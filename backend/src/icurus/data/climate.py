"""Climate series (spec p. 47): NOAA GML CO2, NASA GISTEMP v4 and NOAA CPC ONI, refreshed daily as
reference series; answers read the stored copy."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime

from icurus.data.base import Connector
from icurus.data.reference import ReferenceSeries
from icurus.understand.timeparse import Interval

SEASON_MID = {"DJF": 1, "JFM": 2, "FMA": 3, "MAM": 4, "AMJ": 5, "MJJ": 6, "JJA": 7, "JAS": 8, "ASO": 9, "SON": 10, "OND": 11, "NDJ": 12}


def _iso(y: int, m: int) -> str:
    return datetime(y, m, 1, tzinfo=UTC).isoformat().replace("+00:00", "Z")


def _slice(series: dict, iv: Interval | None) -> dict:
    if iv is None:
        return series
    s, e = iv.iso()
    keep = [i for i, t in enumerate(series["times"]) if s[:7] <= t[:7] and t < e]
    out = {**series, "times": [series["times"][i] for i in keep], "values": [series["values"][i] for i in keep]}
    if "uncertainty" in series:
        out["uncertainty"] = [series["uncertainty"][i] for i in keep]
    return out


class _Co2(ReferenceSeries):
    def parse(self, text: str) -> dict:
        times, values, unc = [], [], []
        for line in text.splitlines():
            if not line.strip() or line.startswith("#"):
                continue
            p = line.split()
            y, m, avg = int(p[0]), int(p[1]), float(p[3])
            if avg < 0:
                continue
            times.append(_iso(y, m))
            values.append(avg)
            u = float(p[7]) if len(p) > 7 else -1
            unc.append(u if u >= 0 else None)
        return {"times": times, "values": values, "uncertainty": unc, "unit": "ppm", "measurand": "concentration_co2", "cadence": "1mo"}


class GmlCo2Mlo(_Co2):
    id = "reference.gml_co2_mlo"
    url = "https://gml.noaa.gov/webdata/ccgg/trends/co2/co2_mm_mlo.txt"


class GmlCo2Global(_Co2):
    id = "reference.gml_co2_global"
    url = "https://gml.noaa.gov/webdata/ccgg/trends/co2/co2_mm_gl.txt"


class Gistemp(ReferenceSeries):
    id = "reference.gistemp_global"
    url = "https://data.giss.nasa.gov/gistemp/tabledata_v4/GLB.Ts+dSST.csv"

    def parse(self, text: str) -> dict:
        lines = text.splitlines()
        start = next(i for i, line in enumerate(lines) if line.startswith("Year,"))
        times, values, annual = [], [], {}
        for row in csv.DictReader(io.StringIO("\n".join(lines[start:]))):
            y = int(row["Year"])
            for m, name in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1):
                v = row.get(name, "***").strip()
                if v and "*" not in v:
                    times.append(_iso(y, m))
                    values.append(float(v))
            jd = row.get("J-D", "***").strip()
            if jd and "*" not in jd:
                annual[str(y)] = float(jd)
        return {"times": times, "values": values, "annual": annual, "unit": "delta_degC", "measurand": "global_temperature_anomaly", "baseline": "1951 to 1980", "cadence": "1mo"}


class Oni(ReferenceSeries):
    id = "reference.cpc_oni"
    url = "https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt"

    def parse(self, text: str) -> dict:
        times, values = [], []
        for line in text.splitlines()[1:]:
            p = line.split()
            if len(p) < 4 or p[0] not in SEASON_MID:
                continue
            times.append(_iso(int(p[1]), SEASON_MID[p[0]]))
            values.append(float(p[3]))
        return {"times": times, "values": values, "unit": "delta_degC", "measurand": "enso_index", "cadence": "3mo running", "note": "time is the middle month of the three-month season"}


class _SeriesConnector(Connector):
    produces = "index_series"
    ttl_kind = "recent"
    ref: type[ReferenceSeries]

    async def fetch(self, target, iv, params):
        return _slice(await self.ref().load(), iv)


class GmlCo2(_SeriesConnector):
    id = "data.gml.co2"
    licence = "Public domain (NOAA GML); citation requested"
    attribution = "NOAA Global Monitoring Laboratory, Mauna Loa and global monthly means"

    async def fetch(self, target, iv, params):
        ref = GmlCo2Global if params.get("site") == "global" else GmlCo2Mlo
        return {**_slice(await ref().load(), iv), "site": "global" if ref is GmlCo2Global else "Mauna Loa"}


class GistempGlobal(_SeriesConnector):
    id = "data.gistemp.global"
    ref = Gistemp
    licence = "Public domain (NASA GISS)"
    attribution = "GISTEMP Team, GISS Surface Temperature Analysis v4, NASA Goddard Institute for Space Studies"


class CpcOni(_SeriesConnector):
    id = "data.cpc.oni"
    ref = Oni
    licence = "Public domain (NOAA CPC)"
    attribution = "NOAA Climate Prediction Center, Oceanic Nino Index"
