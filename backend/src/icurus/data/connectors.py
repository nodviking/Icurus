"""The connectors this deployment can run, by capability id."""

from __future__ import annotations

from icurus.data.astro import ExoplanetArchive, GaiaSource, GzDesiLookup, LegacySurveyCutout, SimbadResolve
from icurus.data.base import Connector
from icurus.data.climate import CpcOni, GistempGlobal, GmlCo2
from icurus.data.cmems import CMEMS
from icurus.data.fdsn import FdsnStations
from icurus.data.openmeteo import (
    OpenMeteoAirQuality,
    OpenMeteoArchive,
    OpenMeteoClimate,
    OpenMeteoFlood,
    OpenMeteoForecast,
    OpenMeteoMarine,
)
from icurus.data.planetary import IauNomenclature, RobbinsCraters
from icurus.data.swpc import Alerts, Aurora, GoesXray, Kp, SolarRegions, SolarWind
from icurus.data.usgs import UsgsCatalogue

CONNECTORS: dict[str, Connector] = {c.id: c for c in (Kp(), GoesXray(), SolarWind(), SolarRegions(), Aurora(), Alerts(), UsgsCatalogue(), FdsnStations(), OpenMeteoForecast(), OpenMeteoArchive(), GmlCo2(), GistempGlobal(), CpcOni(), OpenMeteoMarine(), OpenMeteoAirQuality(), OpenMeteoFlood(), OpenMeteoClimate(), *CMEMS, SimbadResolve(), GaiaSource(), ExoplanetArchive(), LegacySurveyCutout(), GzDesiLookup(), IauNomenclature(), RobbinsCraters())}
