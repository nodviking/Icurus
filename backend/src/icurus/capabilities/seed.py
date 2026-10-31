"""The seed registry (spec p. 64 to 65 Appendix B, Table 42; p. 40 to 42 Tables 22 to 26).

`SPEC_STATUS` is the status the spec targets. The `status` a descriptor carries is today's: only
what this code base can run is "implemented" (G-10). Each work package flips its rows when it
lands. Latency and cost not given by the spec are design estimates by kind (G-15).
"""

from __future__ import annotations

from typing import Any

from icurus.capabilities.descriptor import CapabilityDescriptor

EARTH = ["earth_geographic"]
SKY = ["sky_icrs"]
SUN = ["heliographic"]
MOON = ["selenographic"]
GLOBAL = ["global"]

PC = "Planetary Computer STAC; collection licence applies"
NOAA = "Public domain (US Government work); NOAA attribution requested"
USGS = "Public domain (US Government work, USGS)"
OPEN_METEO = "CC BY 4.0 (Open-Meteo)"
CMEMS = "Copernicus Marine Service licence (free, registration required)"
OWN = "ICURUS code (algorithm from the cited publication)"

# (id, spec status) for the 84 rows in table order
SPEC_STATUS: dict[str, str] = {}

# rows the current code base implements (G-10: honest status)
IMPLEMENTED_NOW = {
    "data.pc.sentinel2", "data.pc.landsat", "data.pc.sentinel1_rtc", "data.pc.cop_dem", "data.pc.jrc_gsw", "data.pc.worldcover",
    "algo.land.index", "algo.land.change_quantification", "algo.land.checks",
    # WP-10a
    "data.swpc.kp", "data.swpc.goes_xray", "data.swpc.solar_wind", "data.swpc.solar_regions", "data.swpc.aurora", "data.swpc.alerts",
    "data.usgs.catalogue", "data.fdsn.stations", "data.openmeteo.forecast", "data.openmeteo.archive",
    "data.gml.co2", "data.gistemp.global", "data.cpc.oni",
    # WP-10b (Open-Meteo and Copernicus Marine pass their live contracts, 31 Oct 2026)
    "data.openmeteo.marine", "data.openmeteo.air_quality", "data.openmeteo.flood", "data.openmeteo.climate",
    "data.cmems.sst", "data.cmems.sea_level", "data.cmems.chlorophyll", "data.cmems.physics_forecast",
    "data.exoplanet_archive", "data.legacysurvey.cutout",
    # WP-11a
    "algo.anomaly", "algo.mann_kendall", "algo.sen_slope", "algo.threshold_events", "algo.noaa_scales", "algo.flare_class",
    "algo.storm_rank", "algo.heat_index", "algo.gr_bvalue", "algo.event_rate_trend", "algo.seismic_energy",
    # WP-11b
    "algo.gev_return_level", "algo.lomb_scargle", "algo.stl", "algo.lagged_correlation", "algo.zonal_stats", "algo.stalta",
    "algo.dynamic_pressure", "algo.crater_sfd", "algo.parallax_distance", "algo.bls", "algo.marine_heatwave",
    "algo.sea_level_trend", "algo.wind_rose", "algo.spi", "algo.aqi_category",
    "algo.selenographic_distance", "algo.absolute_magnitude", "algo.angular_to_physical", "algo.wave_stats",
    "algo.wbgt_estimate", "algo.precip_stats", "algo.stripes",
    # WP-13: implemented only with a passing live self-test on the worker. Terra (2 x T4, checked
    # 31 Oct 2026): Prithvi flood passes; burn scar fails its self-test; the Lunar FM heads pass
    # but stay planned until item 24 (user instruction). Cosmos and Helios: no live worker yet.
    "model.prithvi.flood_segmentation",
}  # fmt: skip

# connectors that are written and tested on recorded responses but stay planned until their live
# check passes: CDS Sesame and the Gaia archive did not answer on 31 Oct 2026; the nomenclature,
# Robbins and Galaxy Zoo DESI tables need their seed downloads (icurus-seed-nomenclature, -robbins,
# -gzdesi) on the deployment
AWAITING_LIVE_CHECK = {"data.simbad.resolve", "data.gaia.source", "data.iau.nomenclature", "data.robbins.craters", "data.gzdesi.lookup"}

_DEFAULTS: dict[str, dict[str, Any]] = {
    "data": {"latency_s": {"p50": 2, "p95": 10}, "cost": {"data_mb": 1}, "checks": ["V-01"]},
    "model": {"latency_s": {"p50": 60, "p95": 180}, "cost": {"gpu_seconds": 40, "data_mb": 50}, "checks": ["V-01", "V-02", "V-03"]},
    "algorithm": {"latency_s": {"p50": 0.5, "p95": 3}, "cost": {}, "checks": ["V-04", "V-06", "V-07"]},
    "composite": {"latency_s": {"p50": 3, "p95": 12}, "cost": {"data_mb": 1}, "checks": ["V-01", "V-05"]},
}


def _p(kind: str, *alts: str, **extra: Any) -> dict[str, Any]:
    return {"kind": kind, "any_of": list(alts), **extra}


SERIES = _p("index_series", "point_timeseries", "flux_timeseries")


def _cap(id: str, kind: str, op: str, consumes: list, produces: list, title: str, summary: str, spec: str = "implemented", **kw: Any) -> CapabilityDescriptor:
    SPEC_STATUS[id] = spec
    d = {**_DEFAULTS[kind], **kw}
    status = "implemented" if id in IMPLEMENTED_NOW else "planned"
    return CapabilityDescriptor(id=id, kind=kind, operation=op, consumes=consumes, produces=produces, title=title, summary=summary, status=status, **d)


def _data(id: str, consumes: list, produces: list, title: str, summary: str, **kw: Any) -> CapabilityDescriptor:
    kw.setdefault("provenance_tag", "measured")
    return _cap(id, "data", "retrieve", consumes, produces, title, summary, **kw)


def _target(*frames: str) -> dict[str, Any]:
    return _p("target", constraints={"frames": list(frames)})


def build() -> list[CapabilityDescriptor]:
    SPEC_STATUS.clear()
    t_earth = _target("earth_geographic")
    caps = [
        # ---- data (rows 1 to 39) ----
        _data("data.pc.sentinel2", [t_earth], [_p("optical_image_stack", constraints={"sensor": ["sentinel-2-l2a"], "bands": ["B02", "B03", "B04", "B08", "B8A", "B11", "B12", "SCL"]})], "Sentinel-2 Level-2A scenes", "Optical scenes at 10 to 20 m from Planetary Computer.", frames=EARTH, licence="Copernicus open data licence (" + PC + ")", validity={"temporal": "2015-06-23/now"}, checks=["V-01", "V-02"]),
        _data("data.pc.landsat", [t_earth], [_p("optical_image_stack", constraints={"sensor": ["landsat-c2-l2"]})], "Landsat Collection 2 Level-2 scenes", "Optical scenes at 30 m from Planetary Computer.", frames=EARTH, licence="Public domain (USGS); " + PC, validity={"temporal": "1982-08-22/now"}, checks=["V-01", "V-02"]),
        _data("data.pc.sentinel1_rtc", [t_earth], [_p("sar_image_stack", constraints={"polarisations": ["vv", "vh"]})], "Sentinel-1 radar (terrain corrected)", "Radar backscatter that sees through cloud.", frames=EARTH, licence="Copernicus open data licence; RTC product CC BY 4.0", validity={"temporal": "2014-10-03/now"}),
        _data("data.pc.cop_dem", [t_earth], [_p("elevation_raster")], "Copernicus DEM GLO-30", "Elevation at 30 m for slope, aspect and terrain shadow.", frames=EARTH, licence="Copernicus DEM licence", provenance_tag="measured"),
        _data("data.pc.jrc_gsw", [t_earth], [_p("raster_mask", classes=["not_water", "permanent_water"])], "JRC Global Surface Water", "Where water has been seen since 1984, to separate rivers from floods.", objects=["surface_water"], frames=EARTH, licence="Open; attribution required (EC JRC)", provenance_tag="catalogue"),
        _data("data.pc.worldcover", [t_earth], [_p("category_raster")], "ESA WorldCover", "Land cover classes at 10 m.", objects=["land_cover"], frames=EARTH, licence="CC BY 4.0 (ESA WorldCover)", provenance_tag="catalogue"),
        _data("data.usgs.catalogue", [t_earth], [_p("event_catalogue")], "USGS earthquake catalogue", "Located earthquakes with magnitudes from the USGS FDSN event service.", measurands=["magnitude", "event_count"], objects=["earthquake"], frames=EARTH, licence=USGS, provenance_tag="catalogue"),
        _data("data.fdsn.stations", [_target("earth_geographic", "station")], [_p("station_list")], "Seismic stations (FDSN)", "Stations near a place with the channels and dates they recorded.", objects=["seismic_station"], frames=["earth_geographic", "station"], licence="FDSN data centre terms (EarthScope and others)", provenance_tag="catalogue"),
        _data("data.fdsn.waveforms", [_p("station_list")], [_p("seismic_waveform_3c")], "Seismic waveforms (FDSN)", "Three-component miniSEED records for a time window.", frames=["station"], licence="FDSN data centre terms (EarthScope and others)", host={"worker": "cosmos", "fallback": "backend"}, cost={"data_mb": 50}),
        _data("data.swpc.kp", [], [_p("index_series")], "Planetary Kp index (NOAA SWPC)", "Three-hourly and one-minute Kp, observed and forecast.", measurands=["kp"], objects=["geomagnetic_storm"], frames=GLOBAL, licence=NOAA, validity={"notes": "Real-time products cover recent days; older values come from the daily archive load"}),
        _data("data.swpc.goes_xray", [], [_p("flux_timeseries")], "GOES X-ray flux (NOAA SWPC)", "0.1 to 0.8 nm X-ray flux from GOES.", measurands=["xray_flux"], objects=["solar_flare"], frames=GLOBAL + SUN, licence=NOAA, validity={"constraints": {"recent_days": 7}, "notes": "Real-time product: the last 7 days"}),
        _data("data.swpc.solar_wind", [], [_p("point_timeseries")], "Solar wind at L1 (NOAA SWPC)", "Plasma speed, density and magnetic field upstream of Earth.", measurands=["solar_wind_speed"], objects=["solar_wind"], frames=GLOBAL, licence=NOAA, validity={"constraints": {"recent_days": 7}, "notes": "Real-time product: the last 7 days"}),
        _data("data.swpc.solar_regions", [], [_p("object_list_with_geometry")], "Solar active regions (NOAA SWPC)", "Numbered active regions with position, area and magnetic class.", objects=["active_region", "sunspot"], frames=SUN, licence=NOAA, provenance_tag="catalogue", validity={"constraints": {"recent_days": 7}, "notes": "Real-time product: the last 7 days"}),
        _data("data.swpc.aurora", [], [_p("gridded_field_2d")], "Aurora forecast (OVATION, NOAA SWPC)", "Probability of visible aurora on a global grid for the next hour.", measurands=["aurora_probability"], objects=["aurora"], frames=GLOBAL + EARTH, licence=NOAA, provenance_tag="forecast"),
        _data("data.swpc.alerts", [], [_p("text_records")], "Space weather alerts (NOAA SWPC)", "Watches, warnings and alerts as issued.", objects=["space_weather_alert"], frames=GLOBAL, licence=NOAA, provenance_tag="catalogue", validity={"constraints": {"recent_days": 7}, "notes": "Real-time product: the last 7 days"}),
        _data("data.suryabench.sdo", [], [_p("solar_image_cube")], "SDO images (Surya Bench)", "AIA and HMI images at 12-minute cadence from the nasa-surya-bench bucket.", objects=["solar_image"], frames=SUN, licence="CC BY 4.0 (Surya Bench)", host={"worker": "helios"}, validity={"temporal": "2010-05-13/2024-07-31"}, cost={"data_mb": 200}),
        _data("data.lunarbench.tiles", [_target("selenographic")], [_p("lunar_tile_bundle")], "Lunar tiles (Lunar FM Bench)", "Image tile bundles from the nasa-lunar-fm-bench bucket.", frames=MOON, licence="Lunar FM Bench licence (verify at build)", host={"worker": "terra"}, cost={"data_mb": 100}),
        _data("data.robbins.craters", [_target("selenographic")], [_p("object_list_with_geometry")], "Robbins lunar crater catalogue", "Craters of 1 km and larger with positions and diameters.", measurands=["crater_count", "crater_diameter"], objects=["crater"], frames=MOON, licence="Robbins (2019) catalogue, public research data", provenance_tag="catalogue"),
        _data("data.iau.nomenclature", [], [_p("target")], "IAU planetary nomenclature", "Named lunar and planetary features with their positions.", objects=["lunar_feature"], frames=MOON, licence="IAU WGPSN / USGS Gazetteer of Planetary Nomenclature", provenance_tag="catalogue"),
        _data("data.legacysurvey.cutout", [_target("sky_icrs")], [_p("galaxy_cutout")], "Legacy Survey image cutout", "A colour cutout of the sky around a position.", objects=["galaxy"], frames=SKY, licence="Legacy Surveys data policy (attribution)", host={"worker": "cosmos", "fallback": "backend"}),
        _data("data.gzdesi.lookup", [_target("sky_icrs")], [_p("morphology_vector")], "Galaxy Zoo DESI catalogue", "Published volunteer morphology for 8.7 million galaxies.", measurands=["morphology_fraction"], objects=["galaxy"], frames=SKY, licence="CC BY 4.0 (Galaxy Zoo DESI, verify at build)", provenance_tag="catalogue"),
        _data("data.simbad.resolve", [], [_p("target")], "SIMBAD name resolver", "Turns a star or galaxy name into a sky position.", frames=SKY, licence="SIMBAD (CDS, Strasbourg) terms of use", provenance_tag="catalogue"),
        _data("data.gaia.source", [_target("sky_icrs")], [_p("astrometry_record")], "Gaia DR3 source", "Position, parallax and photometry of a star.", objects=["star"], frames=SKY, licence="ESA/Gaia/DPAC, CC BY-SA 3.0 IGO", provenance_tag="catalogue"),
        _data("data.mast.lightcurve", [_target("sky_icrs")], [_p("light_curve")], "TESS and Kepler light curves (MAST)", "Brightness over time of a star.", objects=["star", "exoplanet"], frames=SKY, licence="MAST data policy (public)", cost={"data_mb": 20}),
        _data("data.exoplanet_archive", [], [_p("object_list")], "NASA Exoplanet Archive", "Confirmed planets with periods and radii.", measurands=["orbital_period", "planet_radius"], objects=["exoplanet"], frames=SKY, licence="NASA Exoplanet Archive (public)", provenance_tag="catalogue"),
        _data("data.cmems.sst", [t_earth], [_p("gridded_field_3d")], "Sea surface temperature (Copernicus Marine)", "Daily gridded SST; product daily or climatology.", measurands=["temperature"], objects=["sea_surface"], frames=EARTH, licence=CMEMS, params_schema={"product": ["daily", "climatology"]}, cost={"data_mb": 20}),
        _data("data.cmems.sea_level", [t_earth], [_p("gridded_field_3d")], "Sea level anomaly (Copernicus Marine)", "Daily gridded altimetry.", measurands=["sea_level"], objects=["sea_level"], frames=EARTH, licence=CMEMS, cost={"data_mb": 20}),
        _data("data.cmems.chlorophyll", [t_earth], [_p("gridded_field_3d")], "Chlorophyll (Copernicus Marine)", "Ocean colour chlorophyll concentration.", measurands=["chlorophyll"], objects=["phytoplankton"], frames=EARTH, licence=CMEMS, cost={"data_mb": 20}),
        _data("data.cmems.physics_forecast", [t_earth], [_p("gridded_field_4d")], "Ocean physics forecast (Copernicus Marine)", "Temperature, currents and sea level forecast with depth.", measurands=["temperature", "sea_level"], objects=["ocean"], frames=EARTH, licence=CMEMS, provenance_tag="forecast", cost={"data_mb": 50}),
        _data("data.openmeteo.marine", [t_earth], [_p("point_timeseries")], "Marine weather (Open-Meteo)", "Wave height, period and direction at a point.", measurands=["wave_height"], objects=["sea_state"], frames=EARTH, licence=OPEN_METEO, provenance_tag="forecast"),
        _data("data.openmeteo.forecast", [t_earth], [_p("point_timeseries")], "Weather forecast (Open-Meteo)", "Hourly forecast at a point.", measurands=["temperature", "precipitation", "wind_speed", "wind_direction", "humidity"], objects=["weather"], frames=EARTH, licence=OPEN_METEO, provenance_tag="forecast"),
        _data("data.openmeteo.archive", [t_earth], [_p("point_timeseries")], "Historical weather (Open-Meteo, ERA5)", "Hourly and daily reanalysis at a point since 1940.", measurands=["temperature", "precipitation", "wind_speed", "wind_direction", "humidity"], objects=["weather", "climate"], frames=EARTH, licence=OPEN_METEO, provenance_tag="reanalysis", validity={"temporal": "1940-01-01/now"}),
        _data("data.openmeteo.air_quality", [t_earth], [_p("point_timeseries")], "Air quality (Open-Meteo, CAMS)", "Particulate matter and gases at a point.", measurands=["pm25", "air_quality_index"], objects=["air_quality"], frames=EARTH, licence=OPEN_METEO, provenance_tag="forecast"),
        _data("data.openmeteo.flood", [t_earth], [_p("point_timeseries")], "River discharge (Open-Meteo, GloFAS)", "Daily river discharge, past and forecast.", objects=["river_flood"], frames=EARTH, licence=OPEN_METEO, provenance_tag="forecast"),
        _data("data.openmeteo.climate", [t_earth], [_p("point_timeseries")], "Climate projections (Open-Meteo, CMIP6)", "Downscaled daily projections at a point.", measurands=["temperature", "precipitation"], objects=["climate_projection"], frames=EARTH, licence=OPEN_METEO, provenance_tag="model_prediction"),
        _data("data.era5.cds", [t_earth], [_p("gridded_field_3d")], "ERA5 reanalysis (Copernicus CDS)", "Gridded hourly reanalysis for long records.", spec="experimental", measurands=["temperature", "precipitation", "wind_speed"], objects=["climate"], frames=EARTH, licence="Copernicus licence (CDS account required)", provenance_tag="reanalysis", latency_s={"p50": 120, "p95": 900}),
        _data("data.gml.co2", [], [_p("index_series")], "Atmospheric CO2 (NOAA GML)", "Monthly mean CO2 at Mauna Loa and global.", measurands=["concentration_co2"], objects=["greenhouse_gas"], frames=GLOBAL, licence=NOAA),
        _data("data.gistemp.global", [], [_p("index_series")], "Global temperature (NASA GISTEMP v4)", "Monthly and annual global temperature anomalies.", measurands=["global_temperature_anomaly"], objects=["climate"], frames=GLOBAL, licence="Public domain (NASA GISS)"),
        _data("data.cpc.oni", [], [_p("index_series")], "Oceanic Nino Index (NOAA CPC)", "ENSO state from three-month SST anomalies.", measurands=["enso_index"], objects=["enso"], frames=GLOBAL, licence=NOAA),
        # ---- models (rows 40 to 54) ----
        _cap("model.prithvi.flood_segmentation", "model", "segment", [_p("optical_image_stack", constraints={"bands": ["B02", "B03", "B04", "B8A", "B11", "B12"], "sensor": ["sentinel-2-l1c", "sentinel-2-l2a", "hls"], "max_cloud": 20})], [_p("raster_mask", classes=["no_water", "water"])], "Flood extent (Prithvi-EO-2.0)", "Water mask and probability from Sentinel-2 with the Sen1Floods11 head.", measurands=["area"], objects=["flood", "surface_water"], frames=EARTH, validity={"temporal": "2015-06-23/now", "max_area_km2": 2500, "notes": "Trained on Sen1Floods11 chips; optical; fails under cloud"}, skill={"metric": "mIoU", "value": None, "source": "model card"}, cost={"gpu_seconds": 40, "llm_tokens": 0, "data_mb": 300}, host={"worker": "terra"}, provenance_tag="model_prediction", licence="Apache-2.0", checks=["V-01", "V-02", "V-03", "V-08"]),
        _cap("model.prithvi.burn_scar_segmentation", "model", "segment", [_p("optical_image_stack", constraints={"bands": ["B02", "B03", "B04", "B8A", "B11", "B12"], "max_cloud": 20})], [_p("raster_mask", classes=["no_burn", "burn_scar"])], "Burn scars (Prithvi-EO-2.0)", "Burn scar mask and area from the BurnScars head.", measurands=["area"], objects=["burn_scar", "wildfire"], frames=EARTH, validity={"temporal": "2015-06-23/now", "max_area_km2": 2500}, skill={"metric": "mIoU", "source": "model card"}, cost={"gpu_seconds": 40, "data_mb": 300}, host={"worker": "terra"}, provenance_tag="model_prediction", licence="Apache-2.0", checks=["V-01", "V-02", "V-03", "V-08"]),
        _cap("model.prithvi.land_cover", "model", "classify", [_p("optical_image_stack")], [_p("category_raster")], "Land cover (Prithvi-EO-2.0)", "Class map after fine-tuning on a public land cover set.", spec="planned", measurands=["area"], objects=["land_cover"], frames=EARTH, host={"worker": "terra"}, provenance_tag="model_prediction", licence="Apache-2.0"),
        _cap("model.prithvi.embedding", "model", "characterise", [_p("optical_image_stack")], [_p("embedding")], "Patch embeddings (Prithvi-EO-2.0)", "Embeddings for change similarity, Deep Research only.", spec="experimental", objects=["land_surface"], frames=EARTH, host={"worker": "terra"}, provenance_tag="model_prediction", licence="Apache-2.0"),
        _cap("model.phasenet.pick", "model", "detect", [_p("seismic_waveform_3c", constraints={"sampling_hz": 100, "components": ["Z", "N", "E"]})], [_p("phase_picks")], "Seismic phase picks (PhaseNet)", "P and S picks with probabilities per station.", measurands=["phase_arrival_time", "event_count"], objects=["earthquake", "seismic_phase"], frames=["station"], host={"worker": "cosmos", "fallback": "backend"}, cost={"gpu_seconds": 10, "data_mb": 50}, latency_s={"p50": 30, "p95": 120}, provenance_tag="model_prediction", licence="GPL-3.0 (SeisBench)", checks=["V-01", "V-02", "V-03", "V-05"]),
        _cap("model.eqtransformer.detect", "model", "detect", [_p("seismic_waveform_3c")], [_p("event_catalogue")], "Earthquake detection (EQTransformer)", "Event detections with picks.", measurands=["event_count"], objects=["earthquake"], frames=["station"], host={"worker": "cosmos", "fallback": "backend"}, cost={"gpu_seconds": 15, "data_mb": 50}, latency_s={"p50": 40, "p95": 150}, provenance_tag="model_prediction", licence="GPL-3.0 (SeisBench)", checks=["V-01", "V-02", "V-03", "V-05"]),
        _cap("model.surya.forecast_1h", "model", "forecast", [_p("solar_image_cube")], [_p("solar_image_cube")], "Solar image forecast (Surya-1.0)", "The 13 channels one hour after a given time.", spec="experimental", objects=["solar_image"], frames=SUN, validity={"temporal": "2010-05-13/2024-07-31"}, host={"worker": "helios"}, cost={"gpu_seconds": 120, "data_mb": 200}, latency_s={"p50": 120, "p95": 300}, provenance_tag="forecast", licence="Surya licence (verify at build)"),
        _cap("model.surya.flare_probability", "model", "forecast", [_p("solar_image_cube")], [_p("probability")], "Flare probability (Surya-Flare)", "Probability of a C, M or X flare in the next 24 hours, for archive dates.", spec="experimental", measurands=["flare_probability"], objects=["solar_flare"], frames=SUN + GLOBAL, validity={"temporal": "2010-05-13/2024-07-31", "notes": "Research forecasts are not official warnings"}, host={"worker": "helios"}, cost={"gpu_seconds": 120, "data_mb": 200}, latency_s={"p50": 120, "p95": 300}, provenance_tag="model_prediction", licence="GPL-3.0 (Surya-Flare)"),
        _cap("model.surya.ar_segmentation", "model", "segment", [_p("solar_image_cube")], [_p("raster_mask")], "Active region segmentation (Surya)", "Active regions and polarity inversion lines.", spec="planned", objects=["active_region"], frames=SUN, host={"worker": "helios"}, provenance_tag="model_prediction", licence="Surya licence (verify at build)"),
        _cap("model.surya.solar_wind", "model", "forecast", [_p("solar_image_cube")], [_p("point_timeseries")], "Solar wind forecast (Surya)", "Solar wind speed at L1 four days ahead.", spec="planned", measurands=["solar_wind_speed"], objects=["solar_wind"], frames=GLOBAL, host={"worker": "helios"}, provenance_tag="forecast", licence="Surya licence (verify at build)"),
        _cap("model.lunarfm.crater_detection", "model", "detect", [_p("lunar_tile_bundle")], [_p("object_list_with_geometry")], "Crater candidates (Lunar FM)", "Crater candidates with diameters.", spec="planned", measurands=["crater_count", "crater_diameter"], objects=["crater"], frames=MOON, host={"worker": "terra"}, provenance_tag="model_prediction", licence="Lunar FM licence (verify at build)"),
        _cap("model.lunarfm.mare_patch_segmentation", "model", "segment", [_p("lunar_tile_bundle")], [_p("raster_mask")], "Irregular mare patches (Lunar FM)", "Irregular mare patch mask.", spec="planned", measurands=["area"], objects=["mare_patch"], frames=MOON, host={"worker": "terra"}, provenance_tag="model_prediction", licence="Lunar FM licence (verify at build)"),
        _cap("model.lunarfm.ice_prospectivity", "model", "measure", [_p("lunar_tile_bundle")], [_p("gridded_field_2d")], "Ice prospectivity (Lunar FM)", "Ice prospectivity map for polar tiles; model, not measured ice.", spec="planned", measurands=["ice_prospectivity"], objects=["lunar_ice"], frames=MOON, host={"worker": "terra"}, provenance_tag="model_prediction", licence="Lunar FM licence (verify at build)"),
        _cap("model.zoobot.morphology", "model", "classify", [_p("galaxy_cutout")], [_p("morphology_vector")], "Galaxy morphology (Zoobot 2.0)", "Vote-fraction predictions for the Galaxy Zoo decision tree.", measurands=["morphology_fraction"], objects=["galaxy"], frames=SKY, host={"worker": "cosmos", "fallback": "backend"}, cost={"gpu_seconds": 2, "data_mb": 1}, latency_s={"p50": 10, "p95": 60}, provenance_tag="model_prediction", licence="GPL-3.0 (Zoobot)"),
        _cap("model.zoobot.similar", "model", "compare", [_p("galaxy_cutout")], [_p("object_list")], "Similar galaxies (Zoobot)", "Nearest galaxies by encoder embedding within a catalogue sample.", spec="experimental", objects=["galaxy"], frames=SKY, host={"worker": "cosmos"}, provenance_tag="model_prediction", licence="GPL-3.0 (Zoobot)"),
        # ---- algorithms (rows 55 to 84) ----
        _cap("algo.land.index", "algorithm", "measure", [_p("optical_image_stack")], [_p("index_raster")], "Spectral index (NDVI, MNDWI, NBR, NDBI)", "A per-pixel index from an optical stack (existing land engine).", measurands=["index_value"], objects=["vegetation", "surface_water", "burn_scar", "built_up"], frames=EARTH, provenance_tag="derived", licence=OWN, checks=["V-01", "V-02", "V-04"]),
        _cap("algo.land.change_quantification", "algorithm", "compare", [_p("index_raster", constraints={"pair": True}, any_of=["sar_image_stack"])], [_p("raster_mask"), _p("scalar")], "Land change between two periods", "Changed area after checks between two periods (existing land engine, compile_plan and run).", measurands=["area"], objects=["vegetation_change", "vegetation", "flood", "surface_water", "burn_scar", "built_up", "urban_growth", "landslide"], frames=EARTH, validity={"max_area_km2": 2500}, provenance_tag="derived", licence=OWN, latency_s={"p50": 60, "p95": 300}, cost={"data_mb": 400}, checks=["V-01", "V-02", "V-03", "V-06", "V-08"]),
        _cap("algo.land.checks", "algorithm", "characterise", [_p("optical_image_stack"), _p("raster_mask")], [_p("check_results")], "Land confounder checks CC-1 to CC-8", "Clouds, illumination, season, sensors, coverage, snow, model domain and area integrity.", objects=["land_change_check"], frames=EARTH, provenance_tag="derived", licence=OWN, checks=["V-01", "V-02", "V-08"]),
        _cap("algo.anomaly", "algorithm", "compare", [_p("index_series", "point_timeseries", "gridded_field_2d", "gridded_field_3d")], [_p("anomaly")], "Anomaly against a baseline", "Departure and z-score from the baseline mean (default 1991 to 2020).", measurands=["temperature_anomaly"], provenance_tag="derived", licence=OWN, checks=["V-04", "V-06"]),
        _cap("algo.mann_kendall", "algorithm", "trend", [SERIES], [_p("trend_estimate")], "Mann-Kendall trend test", "Whether a series has a monotonic trend, with its p-value.", provenance_tag="derived", licence=OWN),
        _cap("algo.sen_slope", "algorithm", "trend", [SERIES], [_p("trend_estimate")], "Sen's slope", "The median rate of change with an interval.", provenance_tag="derived", licence=OWN),
        _cap("algo.gev_return_level", "algorithm", "characterise", [SERIES], [_p("scalar_with_uncertainty")], "Return level (GEV)", "T-year return level from annual maxima, with an interval.", objects=["extreme_event"], provenance_tag="derived", licence=OWN),
        _cap("algo.threshold_events", "algorithm", "detect", [SERIES], [_p("event_list")], "Threshold events", "Runs above a threshold for at least d samples: start, peak, end.", measurands=["event_count"], objects=["extreme_event", "heatwave"], provenance_tag="derived", licence=OWN),
        _cap("algo.lomb_scargle", "algorithm", "characterise", [_p("light_curve", "index_series", "point_timeseries")], [_p("spectrum")], "Lomb-Scargle periodogram", "Periodicity in unevenly sampled series.", objects=["periodicity"], provenance_tag="derived", licence=OWN),
        _cap("algo.stl", "algorithm", "characterise", [SERIES], [_p("components")], "Seasonal-trend decomposition (STL)", "Trend, season and remainder of a regular series.", objects=["seasonality"], provenance_tag="derived", licence=OWN),
        _cap("algo.lagged_correlation", "algorithm", "correlate", [SERIES, _p("index_series", "point_timeseries", "flux_timeseries")], [_p("scalar_with_uncertainty")], "Lagged correlation", "Pearson and Spearman with lags; effective sample size corrected.", provenance_tag="derived", licence=OWN, checks=["V-04", "V-06", "V-07"]),
        _cap("algo.zonal_stats", "algorithm", "measure", [_p("index_raster", "category_raster", "raster_mask", "gridded_field_2d"), _target("earth_geographic")], [_p("scalar_with_uncertainty")], "Zonal statistics", "Mean, median, percentiles and area above a threshold in an equal-area projection.", measurands=["area", "index_value"], frames=EARTH, provenance_tag="derived", licence=OWN),
        _cap("algo.gr_bvalue", "algorithm", "characterise", [_p("event_catalogue")], [_p("scalar_with_uncertainty")], "Gutenberg-Richter b-value", "Aki maximum likelihood b-value with Shi and Bolt uncertainty.", measurands=["b_value"], objects=["earthquake"], provenance_tag="derived", licence=OWN, checks=["V-01", "V-04", "V-06", "V-08"]),
        _cap("algo.event_rate_trend", "algorithm", "trend", [_p("event_catalogue")], [_p("trend_estimate")], "Seismicity rate trend", "Events per month above completeness with a Mann-Kendall test.", measurands=["event_rate", "event_count"], objects=["earthquake"], provenance_tag="derived", licence=OWN, checks=["V-01", "V-04", "V-06", "V-08"]),
        _cap("algo.seismic_energy", "algorithm", "measure", [_p("event_catalogue")], [_p("scalar")], "Seismic energy", "log10 E = 1.5 M + 4.8, summed per period.", measurands=["seismic_energy"], objects=["earthquake"], provenance_tag="derived", licence=OWN, checks=["V-01", "V-04", "V-06", "V-08"]),
        _cap("algo.stalta", "algorithm", "detect", [_p("seismic_waveform_3c")], [_p("event_list")], "STA/LTA trigger", "Classical trigger with on and off thresholds.", measurands=["event_count"], objects=["earthquake"], frames=["station"], provenance_tag="derived", licence=OWN),
        _cap("algo.flare_class", "algorithm", "classify", [_p("flux_timeseries", constraints={"measurands": ["xray_flux"]})], [_p("event_list")], "Flare class", "GOES peak flux to letter and number, for example M3.2.", measurands=["flare_class", "xray_flux"], objects=["solar_flare"], provenance_tag="derived", licence=OWN),
        _cap("algo.noaa_scales", "algorithm", "classify", [_p("index_series", "flux_timeseries", constraints={"measurands": ["kp", "xray_flux"]})], [_p("category")], "NOAA space weather scales", "G1 to G5 from Kp, R1 to R5 from X-ray flux, S1 to S5 from proton flux.", measurands=["storm_scale"], objects=["geomagnetic_storm", "solar_flare", "radiation_storm"], provenance_tag="derived", licence=OWN),
        _cap("algo.dynamic_pressure", "algorithm", "measure", [_p("point_timeseries", constraints={"measurands": ["solar_wind_speed"]})], [_p("point_timeseries")], "Solar wind dynamic pressure", "P = 1.6726e-6 n v^2 nPa.", measurands=["dynamic_pressure"], objects=["solar_wind"], provenance_tag="derived", licence=OWN),
        _cap("algo.storm_rank", "algorithm", "compare", [_p("index_series", constraints={"measurands": ["kp", "dst"]})], [_p("rank")], "Storm rank", "Peak Kp and minimum Dst ranked against the record.", measurands=["kp", "dst"], objects=["geomagnetic_storm"], provenance_tag="derived", licence=OWN),
        _cap("algo.crater_sfd", "algorithm", "characterise", [_p("object_list_with_geometry")], [_p("distribution")], "Crater size-frequency distribution", "Cumulative N(>=D) per km2 and R-plot with a bootstrap slope.", measurands=["crater_density", "crater_count"], objects=["crater"], provenance_tag="derived", licence=OWN),
        _cap("algo.parallax_distance", "algorithm", "measure", [_p("astrometry_record")], [_p("scalar_with_uncertainty")], "Distance from parallax", "d = 1000 / parallax (mas) when parallax over error > 5.", measurands=["distance"], objects=["star"], provenance_tag="derived", licence=OWN),
        _cap("algo.bls", "algorithm", "detect", [_p("light_curve")], [_p("event_list"), _p("scalar")], "Box least squares transit search", "Transit period, depth and planet radius from a light curve.", measurands=["transit_depth", "orbital_period", "planet_radius"], objects=["exoplanet", "transit"], provenance_tag="derived", licence=OWN),
        _cap("algo.marine_heatwave", "algorithm", "detect", [_p("gridded_field_3d", "point_timeseries", constraints={"measurands": ["temperature"], "objects": ["sea_surface"]})], [_p("event_list")], "Marine heatwaves (Hobday)", "Above the seasonal 90th percentile for at least 5 days; categories I to IV.", measurands=["event_count", "temperature_anomaly"], objects=["marine_heatwave"], provenance_tag="derived", licence=OWN),
        _cap("algo.sea_level_trend", "algorithm", "trend", [_p("gridded_field_3d", constraints={"measurands": ["sea_level"]})], [_p("trend_estimate")], "Sea level trend", "Least squares rate with seasonal harmonics removed, mm/yr.", measurands=["sea_level_rate"], objects=["sea_level"], provenance_tag="derived", licence=OWN),
        _cap("algo.heat_index", "algorithm", "measure", [_p("point_timeseries", constraints={"measurands": ["temperature", "humidity"], "objects": ["weather"]})], [_p("point_timeseries")], "Heat index", "NOAA Rothfusz regression with adjustments.", measurands=["heat_index"], objects=["heat", "heatwave"], provenance_tag="derived", licence=OWN),
        _cap("algo.wind_rose", "algorithm", "characterise", [_p("point_timeseries", constraints={"measurands": ["wind_speed", "wind_direction"]})], [_p("distribution")], "Wind rose", "16 sectors by speed bins.", measurands=["wind_direction", "wind_speed"], objects=["wind"], provenance_tag="derived", licence=OWN),
        _cap("algo.spi", "algorithm", "measure", [_p("point_timeseries", "index_series", constraints={"measurands": ["precipitation"]})], [_p("index_series")], "Standardised Precipitation Index", "Gamma fit to aggregated precipitation mapped to a standard normal.", measurands=["spi"], objects=["drought"], provenance_tag="derived", licence=OWN),
        _cap("algo.aqi_category", "algorithm", "classify", [_p("point_timeseries", constraints={"measurands": ["pm25"]})], [_p("category")], "Air quality category", "The national standard of the location (CPCB India, US EPA elsewhere).", measurands=["air_quality_index"], objects=["air_quality"], provenance_tag="derived", licence=OWN),
        _cap("algo.global_context", "composite", "retrieve", [], [_p("scalars")], "Global climate context", "GISTEMP anomaly, NOAA CO2 and growth rate, and the ENSO state for a year.", measurands=["global_temperature_anomaly", "concentration_co2", "enso_index"], objects=["climate"], frames=GLOBAL, provenance_tag="measured", licence="NASA GISS, NOAA GML and NOAA CPC (public domain)"),
        # G-4: registry rows 85 to 92, algorithms §13 describes outside the 84-row table
        _cap("algo.associate_picks", "algorithm", "detect", [_p("phase_picks"), _p("station_list")], [_p("event_list")], "Associate phase picks into events", "Groups P and S picks from several stations into located events.", spec="planned", measurands=["event_count"], objects=["earthquake"], frames=["station"], provenance_tag="derived", licence=OWN),
        _cap("algo.selenographic_distance", "algorithm", "measure", [_target("selenographic")], [_p("scalar")], "Distance on the Moon", "Great-circle distance on a sphere of radius 1737.4 km.", spec="planned", measurands=["length"], objects=["lunar_feature"], frames=MOON, provenance_tag="derived", licence=OWN),
        _cap("algo.absolute_magnitude", "algorithm", "measure", [_p("astrometry_record")], [_p("scalar_with_uncertainty")], "Absolute magnitude", "M = m - 5 log10(d / 10 pc) - A.", spec="planned", measurands=["absolute_magnitude"], objects=["star"], frames=SKY, provenance_tag="derived", licence=OWN),
        _cap("algo.angular_to_physical", "algorithm", "measure", [_target("sky_icrs")], [_p("scalar")], "Physical size from angular size", "D = theta d for small angles, with the distance or redshift stated.", spec="planned", measurands=["length"], objects=["galaxy"], frames=SKY, provenance_tag="derived", licence=OWN),
        _cap("algo.wave_stats", "algorithm", "characterise", [_p("point_timeseries", constraints={"measurands": ["wave_height"]})], [_p("scalar_with_uncertainty")], "Wave climate", "Significant wave height percentiles and days above a threshold.", spec="planned", measurands=["wave_height"], objects=["sea_state"], frames=EARTH, provenance_tag="derived", licence=OWN),
        _cap("algo.wbgt_estimate", "algorithm", "measure", [_p("point_timeseries", constraints={"measurands": ["temperature", "humidity"], "objects": ["weather"]})], [_p("point_timeseries")], "Wet bulb globe temperature (estimate)", "An estimate from temperature and humidity in shade, labelled as such.", spec="planned", measurands=["heat_index"], objects=["heat", "heatwave"], frames=EARTH, provenance_tag="derived", licence=OWN),
        _cap("algo.precip_stats", "algorithm", "characterise", [_p("point_timeseries", constraints={"measurands": ["precipitation"]})], [_p("scalar_with_uncertainty")], "Precipitation statistics", "Totals, wet-day frequency, intensity percentiles and the longest dry spell.", spec="planned", measurands=["precipitation"], objects=["rainfall", "drought"], frames=EARTH, provenance_tag="derived", licence=OWN),
        _cap("algo.stripes", "algorithm", "compare", [_p("index_series", "point_timeseries", constraints={"measurands": ["temperature", "global_temperature_anomaly"]})], [_p("index_series")], "Warming stripes", "Annual anomalies from the baseline with the numeric trend.", spec="planned", measurands=["temperature_anomaly"], objects=["climate", "warming"], provenance_tag="derived", licence=OWN),
    ]
    return caps
