"""Measurand validation after extraction (spec p. 66): the model is asked for a measurand from the
list; anything else is mapped through a small synonym table, and an ask with no match becomes an
explanation."""

from __future__ import annotations

import re

from icurus.capabilities.vocab import MEASURANDS

SYNONYMS: dict[str, str] = {
    "kp_index": "kp", "planetary_k_index": "kp", "geomagnetic_activity": "kp",
    "storm_strength": "storm_scale", "storm_severity": "storm_scale", "storm_level": "storm_scale", "g_scale": "storm_scale",
    "aurora": "aurora_probability", "aurora_visibility": "aurora_probability", "aurora_extent": "aurora_probability",
    "sst": "temperature", "sea_surface_temperature": "temperature", "air_temperature": "temperature", "temp": "temperature",
    "sst_anomaly": "temperature_anomaly", "warming": "temperature_anomaly",
    "rainfall": "precipitation", "rain": "precipitation",
    "flood_area": "area", "flooded_area": "area", "water_area": "area", "burned_area": "area", "vegetation_loss": "area", "changed_area": "area",
    "ndvi": "index_value", "vegetation_index": "index_value",
    "co2": "concentration_co2", "carbon_dioxide": "concentration_co2",
    "earthquake_count": "event_count", "number_of_earthquakes": "event_count", "heatwave_days": "event_count",
    "earthquake_rate": "event_rate", "seismicity_rate": "event_rate", "seismicity": "event_rate",
    "galaxy_type": "morphology_fraction", "morphology": "morphology_fraction", "galaxy_morphology": "morphology_fraction",
    "flare_strength": "flare_class", "x_ray_flux": "xray_flux",
    "crater_density_per_km2": "crater_density", "cratering": "crater_density", "number_of_craters": "crater_count",
    "aqi": "air_quality_index", "pm2_5": "pm25", "pm2.5": "pm25",
    "wave_heights": "wave_height", "sea_level_rise": "sea_level_rate",
    "enso": "enso_index", "oni": "enso_index", "el_nino": "enso_index",
}  # fmt: skip


def canonical(measurand: str) -> str | None:
    m = re.sub(r"[\s\-]+", "_", measurand.strip().lower())
    if m in MEASURANDS:
        return m
    return SYNONYMS.get(m)
