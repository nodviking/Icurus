"""The shared vocabulary (spec p. 28 §8.1, p. 64 Appendix A): operations, data kinds, frames and
measurands with canonical units."""

OPERATIONS = ("retrieve", "measure", "detect", "segment", "classify", "forecast", "trend", "compare", "correlate", "characterise", "explain")

FRAMES = ("earth_geographic", "sky_icrs", "heliographic", "selenographic", "station", "global")

# Table 41 (34 seed kinds)
SEED_DATA_KINDS = (
    "target", "station_list", "optical_image_stack", "sar_image_stack", "elevation_raster", "index_raster",
    "category_raster", "raster_mask", "embedding", "seismic_waveform_3c", "phase_picks", "event_catalogue",
    "event_list", "flux_timeseries", "index_series", "point_timeseries", "solar_image_cube", "lunar_tile_bundle",
    "object_list", "object_list_with_geometry", "galaxy_cutout", "morphology_vector", "astrometry_record", "light_curve",
    "gridded_field_2d", "gridded_field_3d", "gridded_field_4d", "anomaly", "trend_estimate", "spectrum",
    "distribution", "scalar_with_uncertainty", "probability", "text_explanation",
)  # fmt: skip
# G-13: kinds the Appendix B registry produces that Table 41 does not list
EXTRA_DATA_KINDS = ("text_records", "check_results", "components", "rank", "scalar", "scalars", "category")
DATA_KINDS = SEED_DATA_KINDS + EXTRA_DATA_KINDS

# kinds that carry one value per time step; "series" in Appendix B means any of these
SERIES_KINDS = ("index_series", "point_timeseries", "flux_timeseries", "light_curve")

# Appendix A measurands with canonical units (p. 28 gives the units it names; the rest are
# chosen as the SI or customary unit of each field, recorded as G-14)
MEASURANDS: dict[str, str] = {
    "area": "km^2",
    "length": "km",
    "index_value": "1",
    "temperature": "degC",
    "temperature_anomaly": "delta_degC",
    "sea_level": "m",
    "sea_level_rate": "mm/yr",
    "chlorophyll": "mg/m^3",
    "wave_height": "m",
    "wind_speed": "m/s",
    "wind_direction": "deg",
    "precipitation": "mm",
    "humidity": "percent",
    "heat_index": "degC",
    "air_quality_index": "1",
    "pm25": "ug/m^3",
    "concentration_co2": "ppm",
    "global_temperature_anomaly": "delta_degC",
    "enso_index": "delta_degC",
    "spi": "1",
    "magnitude": "1",
    "event_count": "count",
    "event_rate": "count/month",
    "b_value": "1",
    "seismic_energy": "J",
    "phase_arrival_time": "s",
    "kp": "1",
    "dst": "nT",
    "storm_scale": "category",
    "xray_flux": "W/m^2",
    "flare_class": "category",
    "flare_probability": "1",
    "solar_wind_speed": "km/s",
    "dynamic_pressure": "nPa",
    "aurora_probability": "percent",
    "crater_count": "count",
    "crater_density": "1/km^2",
    "crater_diameter": "km",
    "ice_prospectivity": "1",
    "distance": "pc",
    "absolute_magnitude": "mag",
    "transit_depth": "ppm",
    "orbital_period": "day",
    "planet_radius": "earth_radius",
    "morphology_fraction": "1",
    "probability": "1",
}

PROVENANCE_TAGS = ("measured", "derived", "model_prediction", "reanalysis", "forecast", "catalogue", "explanation", "unavailable")

VALIDITY_CHECKS = ("V-01", "V-02", "V-03", "V-04", "V-05", "V-06", "V-07", "V-08")

HOSTS = ("backend", "terra", "helios", "cosmos")

OBJECTS = (
    "active_region", "air_quality", "aurora", "built_up", "burn_scar", "climate", "climate_projection",
    "crater", "drought", "earthquake", "enso", "exoplanet", "extreme_event", "flood", "galaxy",
    "geomagnetic_storm", "greenhouse_gas", "heat", "heatwave", "land_change_check", "land_cover",
    "land_surface", "landslide", "lunar_feature", "lunar_ice", "mare_patch", "marine_heatwave", "ocean",
    "periodicity", "phytoplankton", "radiation_storm", "rainfall", "river_flood", "sea_level", "sea_state",
    "sea_surface", "seasonality", "seismic_phase", "seismic_station", "solar_flare", "solar_image",
    "solar_wind", "space_weather_alert", "star", "sunspot", "surface_water", "transit", "urban_growth",
    "vegetation", "vegetation_change", "warming", "weather", "wildfire", "wind",
)
