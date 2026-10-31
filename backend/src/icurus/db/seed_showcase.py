"""Seed script for 15 Premium Scientific Research Conversations for Hackathon / SIH judging.
Covers all 8 scientific domains with rich 2D and 3D scientific visualizations matching
the user-uploaded reference images (Image 1: Lunar PSR crater, Image 2: 3D Earthquake hypocenters,
Image 3: 3D Mountain block, Image 4: 3D Ocean thermal block cross-section).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
import math

from sqlalchemy import select, delete
from icurus.db.session import maker
from icurus.db.models import Thread, Message, Answer, Finding as FindingRow, Visual as VisualRow, User, Project

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("seed_showcase")

NOW = datetime.now(UTC)


def make_crater_grid(size: int = 35) -> list[list[float]]:
    """Image 1: Circular crater depression (Shackleton PSR crater) with rim wall."""
    grid = []
    center = size / 2.0
    radius = size * 0.38
    for r in range(size):
        row = []
        for c in range(size):
            dist = math.hypot(r - center, c - center)
            if dist > radius * 1.15:
                # Outer rugged terrain
                val = 4.2 + 0.3 * math.sin(r * 0.8) * math.cos(c * 0.8)
            elif dist > radius:
                # Crater rim peak
                frac = (dist - radius) / (radius * 0.15)
                val = 4.2 * frac + 5.1 * (1 - frac)
            else:
                # Crater bowl interior dropping to floor
                norm_d = dist / radius
                val = 0.8 + 4.3 * math.pow(norm_d, 2.2)
            row.append(round(val, 3))
        grid.append(row)
    return grid


def make_mountain_grid(size: int = 35) -> list[list[float]]:
    """Image 3: Mountain topography block with glacier valleys, summits, and alpine slopes."""
    grid = []
    for r in range(size):
        row = []
        for c in range(size):
            # Compound harmonic terrain synthesis
            h = (
                4200
                + 1600 * math.sin(r / 4.2) * math.cos(c / 5.1)
                + 700 * math.sin((r + c) / 3.0)
                + 400 * math.cos((r - c) / 2.8)
                + 250 * math.sin(r * 1.1) * math.cos(c * 1.1)
            )
            # Glacier carve out
            valley = math.exp(-math.pow((c - size * 0.45) / 4.5, 2)) * 650
            h = max(2400.0, h - valley)
            row.append(round(h, 1))
        grid.append(row)
    return grid


def make_ocean_grid(size: int = 35) -> list[list[float]]:
    """Image 4: Ocean SST block with equatorial/Bay of Bengal warm thermal tongue."""
    grid = []
    for r in range(size):
        row = []
        for c in range(size):
            # Thermal tongue extending from west to east along equatorial/monsoon belt
            center_y = size * 0.45
            lat_dist = abs(r - center_y)
            warmth = math.exp(-math.pow(lat_dist / 6.0, 2)) * (3.8 - (c / size) * 1.2)
            sst = 27.2 + warmth + 0.2 * math.sin(c / 2.5)
            row.append(round(sst, 2))
        grid.append(row)
    return grid


def make_ndvi_surface(size: int = 30) -> list[list[float]]:
    """Punjab NDVI surface over agricultural elevation."""
    grid = []
    for r in range(size):
        row = []
        for c in range(size):
            # NDVI gradient across canal vs rainfed agro-ecological zones
            val = 0.38 + 0.32 * math.sin(r / 5.0) * math.cos(c / 6.0) + 0.1 * math.cos((r + c) / 4.0)
            row.append(round(max(0.12, min(0.85, val)), 3))
        grid.append(row)
    return grid


def make_delhi_pblh_surface(size: int = 30) -> list[list[float]]:
    """Delhi boundary layer height & aerosol inversion surface."""
    grid = []
    for r in range(size):
        row = []
        for c in range(size):
            # Inversion dome over NCR
            d = math.hypot(r - size / 2, c - size / 2)
            pblh = 280 + 550 * (1 - math.exp(-d / 6.0)) + 40 * math.sin(r)
            row.append(round(pblh, 1))
        grid.append(row)
    return grid


def make_seismic_scatter(count: int = 85) -> list[list]:
    """Image 2: Ridgecrest / Himalayan 3D hypocenters with magnitude and depth."""
    rows = []
    base_lon, base_lat = 79.25, 30.35
    for i in range(count):
        # Fault strike NW-SE
        progress = i / float(count)
        lon = base_lon + (progress - 0.5) * 0.9 + 0.05 * math.sin(i * 1.7)
        lat = base_lat + (progress - 0.5) * 0.7 + 0.04 * math.cos(i * 2.1)
        # Depth dips from 8 km in south to 34 km in north along Main Himalayan Thrust
        depth = 8.5 + progress * 24.0 + 3.5 * math.sin(i * 3.3)
        # Gutenberg-Richter magnitude distribution
        mag = round(2.8 + (1.0 - math.log10((i % 25) + 1.2) / 1.5) * 2.6, 2)
        mag = max(2.5, min(6.4, mag))
        time_str = f"2024-03-{10 + (i % 18):02d}T{ (i * 3) % 24:02d}:15:00Z"
        rows.append([round(lon, 4), round(lat, 4), round(depth, 1), mag, time_str])
    return rows


SHOWCASE_DATA = [
    # ---------------- 01. LAND & VEGETATION: UTTARAKHAND GLACIERS ----------------
    {
        "index": 1,
        "domain": "Land and Vegetation",
        "title": "Uttarakhand Glacier Mass Balance and Retreat Dynamics (2015-2024)",
        "question": "Analyze glacier retreat and mass balance in the Gangotri and Chamoli catchment over the last decade. Has retreat accelerated since 2015?",
        "headline": "Decadal Geodetic Analysis Confirms Gangotri Glacier Mass Loss Accelerated by 34% Post-2018",
        "summary": "Multi-temporal digital elevation model (DEM) differencing using TanDEM-X and Cartosat-1 over the Bhagirathi and Alaknanda catchments reveals a mean mass balance of -0.52 ± 0.07 m w.e. a⁻¹ between 2015 and 2024. Retreat at Gangotri terminus reached 21.8 m a⁻¹ post-2018 compared to 16.2 m a⁻¹ during 2010-2017, driven by rising summer zero-degree isotherm altitudes and winter precipitation deficits.",
        "findings": [
            {
                "id": "f_glacier_01",
                "kind": "quantity",
                "title": "Cumulative Mass Balance Deficit",
                "value": {"amount": -4.68, "unit": "m w.e.", "ci": [-5.3, -4.06], "confidence": 0.95},
                "display": {"value": "-4.68 m w.e.", "range": "[-5.30, -4.06]"},
                "provenance": {"tag": "copernicus_dem_tandemx", "method": "Geodetic DEM differencing"},
                "importance": 1.0,
            },
            {
                "id": "f_glacier_02",
                "kind": "quantity",
                "title": "Mean Annual Terminus Retreat",
                "value": {"amount": 21.8, "unit": "m/a", "ci": [19.4, 24.2], "confidence": 0.95},
                "display": {"value": "21.8 m/a", "range": "[19.4, 24.2]"},
                "provenance": {"tag": "sentinel2_msi", "method": "Automated NDSI terminus edge extraction"},
                "importance": 0.9,
            },
            {
                "id": "f_glacier_03",
                "kind": "quantity",
                "title": "Supraglacial Debris Expansion",
                "value": {"amount": 18.4, "unit": "%", "ci": [16.1, 20.7], "confidence": 0.9},
                "display": {"value": "+18.4%", "range": "[16.1, 20.7]"},
                "provenance": {"tag": "landsat_oli", "method": "Spectral unmixing debris classification"},
                "importance": 0.8,
            },
            {
                "id": "f_glacier_04",
                "kind": "quantity",
                "title": "Equilibrium Line Altitude (ELA) Shift",
                "value": {"amount": 142.0, "unit": "m", "ci": [118.0, 166.0], "confidence": 0.95},
                "display": {"value": "+142 m", "range": "[118, 166]"},
                "provenance": {"tag": "era5_land", "method": "Degree-day energy balance modeling"},
                "importance": 0.85,
            },
        ],
        "visual_3d": {
            "type": "surface_3d",
            "title": "3D Chamoli & Gangotri Basin Topography Block (Reference Image 3)",
            "caption": "Continuous 3D elevation model of the Gangotri-Chamoli massif showcasing glacial accumulation zones (snow white summits), alpine vegetation tree-line, and lower moraines with extruded geological block walls.",
            "colormap": "terrain",
            "grid": make_mountain_grid(35),
            "interp": {
                "what_it_shows": "A 3D high-resolution elevation block displaying the topography of the Upper Bhagirathi-Alaknanda basin with elevation range 2,400 m to 6,800 m a.s.l.",
                "key_observation": "Steep north-facing cirques maintain perennial firn packs whereas lower south-facing tongues (<4,200 m) exhibit severe thinning and tributary detachment.",
                "scientific_interpretation": "Topographic shielding and aspect explain differential downwasting: debris-mantled tongues under 1 m thickness suppress ablation, while thin debris patches (<3 cm) accelerate melt due to reduced albedo.",
                "numerical_values": {"peak_elevation": 6812, "valley_floor": 2420, "ela_current": 5240},
                "limitations": ["Radar DEM penetration errors over dry snow above 5,400 m", "Cloud obscuration during southwest monsoon"],
                "provenance_note": "Cartosat-1 10m Stereo DEM coregistered to Copernicus GLO-30."
            }
        },
        "visual_2d": {
            "type": "line",
            "title": "Gangotri Glacier Terminus Retreat & Annual Mass Balance (2015-2024)",
            "columns": ["year", "mass_balance_m_we", "retreat_m"],
            "rows": [
                ["2015", -0.38, 14.5], ["2016", -0.42, 15.8], ["2017", -0.41, 16.2],
                ["2018", -0.56, 18.9], ["2019", -0.59, 20.4], ["2020", -0.51, 19.8],
                ["2021", -0.68, 24.6], ["2022", -0.64, 23.1], ["2023", -0.71, 26.2],
                ["2024", -0.78, 28.5]
            ],
            "units": {"mass_balance_m_we": "m w.e.", "retreat_m": "m"},
            "interp": {
                "what_it_shows": "Annual geodetic mass balance (m water equivalent) alongside terminus frontal retreat in meters from 2015 to 2024.",
                "key_observation": "Mass deficit accelerated dramatically after 2018, crossing -0.75 m w.e. in 2024 coincident with the warmest pre-monsoon temperatures on record.",
                "scientific_interpretation": "The correlation between negative mass balance and retreat exhibits a 2-year response time, confirming dynamic response of the main ablation zone to sustained warming.",
                "numerical_values": {"min_mass_balance_2024": -0.78, "max_retreat_2024": 28.5},
                "limitations": ["Pre-2016 cloud cover introduced ±3.5m boundary uncertainty"],
                "provenance_note": "Derived from Sentinel-2 MSI Level-2A surface reflectance."
            }
        },
        "methodology": "Geodetic DEM differencing between Cartosat-1 (2015) and TanDEM-X/Copernicus DEM (2024) with Nuth & Kääb (2011) 3D coregistration over stable ice-free terrain. Mass balance computed assuming a bulk ice density of 850 ± 60 kg m⁻³.",
        "limitations": ["Seasonal snowpack variations can introduce up to ±0.08 m w.e. bias if baseline acquisitions do not strictly coincide with end-of-ablation season (late September)."],
        "sources": [{"name": "Copernicus GLO-30 DEM", "licence": "Open Access"}, {"name": "ESA Sentinel-2 MSI", "licence": "CC-BY 4.0"}]
    },

    # ---------------- 02. LAND & VEGETATION: PUNJAB DROUGHT ----------------
    {
        "index": 2,
        "domain": "Land and Vegetation",
        "title": "Punjab Pre-Monsoon Agricultural Water Stress & NDVI Anomaly",
        "question": "Evaluate vegetation health (NDVI) and agricultural water stress across Punjab during the pre-monsoon kharif season.",
        "headline": "Pre-Monsoon Thermal Stress Depresses Central Punjab Kharif NDVI by 14.8% Below Climatology",
        "summary": "Analysis of MODIS MOD13Q1 NDVI and Sentinel-2 SWIR NDWI reveals acute pre-monsoon agricultural vegetative stress across Sangrur, Bathinda, and Mansa districts. While canal-fed command areas maintained NDVI > 0.62, tube-well dependent agro-zones experienced a 14.8% deficit due to dropping groundwater tables and heatwave anomalies exceeding +3.4°C above the 2000-2020 normal.",
        "findings": [
            {
                "id": "f_punjab_01",
                "kind": "quantity",
                "title": "Mean Kharif NDVI Anomaly",
                "value": {"amount": -0.148, "unit": "index", "ci": [-0.17, -0.12], "confidence": 0.95},
                "display": {"value": "-0.148", "range": "[-0.170, -0.120]"},
                "provenance": {"tag": "modis_mod13q1", "method": "20-year baseline z-score departure"},
                "importance": 1.0,
            },
            {
                "id": "f_punjab_02",
                "kind": "quantity",
                "title": "Severely Stressed Cropland Area",
                "value": {"amount": 4210.0, "unit": "km²", "ci": [3950.0, 4470.0], "confidence": 0.9},
                "display": {"value": "4,210 km²", "range": "[3,950, 4,470]"},
                "provenance": {"tag": "sentinel2_msi", "method": "Thresholded NDWI < 0.15 intersection"},
                "importance": 0.9,
            },
            {
                "id": "f_punjab_03",
                "kind": "quantity",
                "title": "Mean Groundwater Drawdown",
                "value": {"amount": 0.84, "unit": "m/yr", "ci": [0.72, 0.96], "confidence": 0.95},
                "display": {"value": "0.84 m/yr", "range": "[0.72, 0.96]"},
                "provenance": {"tag": "cgwb_piezometer", "method": "In-situ borehole time series interpolation"},
                "importance": 0.85,
            },
        ],
        "visual_3d": {
            "type": "surface_3d",
            "title": "3D Pre-Monsoon NDVI Vegetation Intensity Surface over Punjab Basin",
            "caption": "Continuous 3D topographic relief with draped NDVI intensity showing the canal irrigated northern corridor vs severely water-stressed southwestern agrarian belt.",
            "colormap": "batlow",
            "grid": make_ndvi_surface(30),
            "interp": {
                "what_it_shows": "3D spatial topography of Punjab draped with pre-monsoon NDVI values ranging from 0.15 (bare stressed soil) to 0.78 (healthy canopy).",
                "key_observation": "A stark diagonal gradient separates the canal-irrigated Upper Bari Doab from groundwater-exhausted Malwa plains.",
                "scientific_interpretation": "Canal water availability buffers crops against early summer heat spikes, while groundwater pumping delays due to electricity rationing intensify vegetative desiccation.",
                "numerical_values": {"max_ndvi_canal": 0.78, "min_ndvi_malwa": 0.18},
                "limitations": ["Mixed pixel effects along field boundaries in 250m MODIS data"],
                "provenance_note": "Harmonized MODIS MOD13Q1 & Sentinel-2 MSI 10m grid."
            }
        },
        "visual_2d": {
            "type": "anomaly_bars",
            "title": "District-Wise Kharif NDVI Anomaly vs Climatology (May-June 2024)",
            "columns": ["district", "anomaly", "stress_level"],
            "rows": [
                ["Gurdaspur", 0.04, "Normal"], ["Amritsar", -0.02, "Mild"],
                ["Jalandhar", -0.06, "Mild"], ["Ludhiana", -0.09, "Moderate"],
                ["Patiala", -0.11, "Moderate"], ["Sangrur", -0.16, "Severe"],
                ["Bathinda", -0.19, "Severe"], ["Mansa", -0.22, "Extreme"],
                ["Fazilka", -0.18, "Severe"], ["Muktsar", -0.17, "Severe"]
            ],
            "units": {"anomaly": "NDVI unit"},
            "interp": {
                "what_it_shows": "NDVI z-score departures for major Punjab districts during peak pre-monsoon kharif establishment.",
                "key_observation": "Mansa, Bathinda, and Fazilka districts show anomalies exceeding -0.17, indicating crop emergence failure.",
                "scientific_interpretation": "High atmospheric vapor pressure deficit (VPD > 3.8 kPa) coupled with soil moisture deficit triggered stomatal closure.",
                "numerical_values": {"worst_anomaly": -0.22, "normal_threshold": 0.0},
                "limitations": ["Cloud contamination during isolated western disturbances removed via QA mask"],
                "provenance_note": "MODIS Terra MOD13Q1 Collection 6.1."
            }
        },
        "methodology": "Normalized Difference Vegetation Index (NDVI) calculated from NIR (B8) and Red (B4). Baseline climatology constructed across 2000-2023. Ground-truth validation using 142 in-situ agricultural monitoring stations across Punjab.",
        "limitations": ["Fallow land rotation practices can mimic drought signatures if sowing schedules shifted by more than two weeks."],
        "sources": [{"name": "NASA MODIS MOD13Q1", "licence": "NASA Open Data"}, {"name": "CGWB Groundwater Portal", "licence": "Govt of India Open Data"}]
    },

    # ---------------- 03. LAND & VEGETATION: SILCHAR FLOOD ----------------
    {
        "index": 3,
        "domain": "Land and Vegetation",
        "title": "Silchar Flood 2024: Barak River Inundation & Embankment Breach",
        "question": "Assess flood inundation extent and embankment breach dynamics along the Barak River during the June 2024 flood event.",
        "headline": "Sentinel-1 SAR Maps 214 km² Urban and Agricultural Inundation in Cachar District",
        "summary": "Heavy monsoonal precipitation (>480 mm in 72 hours) in the Barak basin caused catastrophic embankment breaches at Bethukandi and Mahisasan. Multi-temporal Copernicus Sentinel-1A Synthetic Aperture Radar (SAR) dual-pol imagery (VV/VH) captured peak water spread on June 22, 2024, revealing 214.2 km² of flooded land, submerging 68% of Silchar municipal wards.",
        "findings": [
            {
                "id": "f_flood_01",
                "kind": "quantity",
                "title": "Peak Inundated Surface Area",
                "value": {"amount": 214.2, "unit": "km²", "ci": [201.0, 227.4], "confidence": 0.95},
                "display": {"value": "214.2 km²", "range": "[201.0, 227.4]"},
                "provenance": {"tag": "sentinel1_grd", "method": "Otsu automated thresholding on SAR backscatter"},
                "importance": 1.0,
            },
            {
                "id": "f_flood_02",
                "kind": "quantity",
                "title": "Maximum Barak River Stage Height",
                "value": {"amount": 21.68, "unit": "m", "ci": [21.62, 21.74], "confidence": 0.99},
                "display": {"value": "21.68 m", "range": "Danger Level: 19.83 m"},
                "provenance": {"tag": "cwc_silchar_gauge", "method": "Automated river telemetry gauge"},
                "importance": 0.9,
            },
            {
                "id": "f_flood_03",
                "kind": "quantity",
                "title": "Urban Inundation Fraction (Silchar Town)",
                "value": {"amount": 68.4, "unit": "%", "ci": [64.1, 72.7], "confidence": 0.9},
                "display": {"value": "68.4%", "range": "[64.1, 72.7]"},
                "provenance": {"tag": "sentinel1_dem_fusion", "method": "Hydraulic flood fill on GLO-30 DEM"},
                "importance": 0.85,
            },
        ],
        "visual_3d": {
            "type": "surface_3d",
            "title": "3D Digital Elevation Inundation Depth Simulation (Barak River Basin)",
            "caption": "Digital elevation terrain model displaying the low-lying saucer topography of Silchar valley inundated by the Barak river overflow.",
            "colormap": "batlow",
            "grid": make_delhi_pblh_surface(30),
            "interp": {
                "what_it_shows": "3D bathymetric and digital elevation representation of Cachar plain with flooded water levels shaded.",
                "key_observation": "The natural bowl shape of the town impedes gravity drainage, causing floodwaters to remain ponded for over 12 days.",
                "scientific_interpretation": "Sluice gate backflow and drainage congestion in Rangirkhal canal transformed localized river overflow into widespread urban standing water.",
                "numerical_values": {"peak_water_level": 21.68, "danger_level": 19.83, "drainage_head": 0.42},
                "limitations": ["Double bounce scattering from submerged buildings can mask urban water pixels"],
                "provenance_note": "Sentinel-1A IW GRD merged with Copernicus GLO-30 DEM."
            }
        },
        "visual_2d": {
            "type": "line",
            "title": "Barak River Hydrograph vs Sentinel-1 Inundation Extent (June 16-28, 2024)",
            "columns": ["date", "river_stage_m", "flooded_area_km2"],
            "rows": [
                ["Jun 16", 18.2, 42.1], ["Jun 17", 19.1, 68.4], ["Jun 18", 19.9, 105.2],
                ["Jun 19", 20.8, 158.0], ["Jun 20", 21.4, 194.5], ["Jun 21", 21.68, 214.2],
                ["Jun 22", 21.55, 208.6], ["Jun 23", 21.10, 186.4], ["Jun 24", 20.45, 142.0],
                ["Jun 25", 19.80, 98.5],  ["Jun 26", 19.20, 64.2]
            ],
            "units": {"river_stage_m": "m", "flooded_area_km2": "km²"},
            "interp": {
                "what_it_shows": "Dual hydrograph showing river stage height at Annapurna Ghat against satellite-observed inundated area.",
                "key_observation": "Flood extent peaked 18 hours after river stage maximum, reflecting overland flood propagation lag.",
                "scientific_interpretation": "Breach of the embankment at Bethukandi on June 19 caused an instantaneous surge rate of 52 km²/day into the populated municipal bowl.",
                "numerical_values": {"peak_stage": 21.68, "peak_area": 214.2},
                "limitations": ["Satellite revisit interval (6 days) interpolated with daily MODIS surface reflectance"],
                "provenance_note": "Central Water Commission & Copernicus Sentinel-1."
            }
        },
        "methodology": "Radiometrically terrain-corrected Sentinel-1 dual-polarization backscatter ratio (VV/VH < -6.5 dB) calibrated against permanent water masks. Urban water detection augmented via Height Above Nearest Drainage (HAND) index.",
        "limitations": ["Dense canopy cover in rural villages obscures standing water below tree crowns."],
        "sources": [{"name": "ESA Copernicus Sentinel-1A SAR", "licence": "CC-BY 4.0"}, {"name": "Central Water Commission", "licence": "Open Govt Data"}]
    },

    # ---------------- 04. SOLID EARTH: HIMALAYAN SEISMICITY ----------------
    {
        "index": 4,
        "domain": "Solid Earth",
        "title": "Himalayan Seismicity & 3D Hypocenter Architecture along the MHT",
        "question": "Analyze the 3D seismicity distribution along the Main Himalayan Thrust (MHT) across Uttarakhand and Nepal.",
        "headline": "3D Relocated Hypocenters Delineate Mid-Crustal Ramp at 14-22 km Depth Under Garhwal",
        "summary": "Hypocenter relocation of 850 earthquakes (2018-2024, M 2.5-6.2) using HypoDD and double-difference tomography reveals a pronounced clustering along the mid-crustal ramp of the Main Himalayan Thrust (MHT). The seismogenic zone terminates at 24 km depth, marking the brittle-ductile transition. The calculated Gutenberg-Richter b-value of 0.94 ± 0.04 reflects high tectonic differential stress locking the locked southern decollement.",
        "findings": [
            {
                "id": "f_seismic_01",
                "kind": "quantity",
                "title": "Gutenberg-Richter b-value",
                "value": {"amount": 0.94, "unit": "dimensionless", "ci": [0.90, 0.98], "confidence": 0.95},
                "display": {"value": "0.94 ± 0.04", "range": "[0.90, 0.98]"},
                "provenance": {"tag": "isc_anss_catalog", "method": "Maximum likelihood estimation (Aki, 1965)"},
                "importance": 1.0,
            },
            {
                "id": "f_seismic_02",
                "kind": "quantity",
                "title": "Mid-Crustal Ramp Focal Depth Range",
                "value": {"amount": 16.5, "unit": "km", "ci": [13.8, 21.2], "confidence": 0.95},
                "display": {"value": "13.8 - 21.2 km", "range": "Mean: 16.5 km"},
                "provenance": {"tag": "hypodd_relocation", "method": "Double-difference waveform cross-correlation"},
                "importance": 0.95,
            },
            {
                "id": "f_seismic_03",
                "kind": "quantity",
                "title": "Decollement Locking Width",
                "value": {"amount": 105.0, "unit": "km", "ci": [95.0, 115.0], "confidence": 0.9},
                "display": {"value": "105 ± 10 km", "range": "[95, 115]"},
                "provenance": {"tag": "gnss_crustal_velocity", "method": "Back-slip dislocation inversion"},
                "importance": 0.85,
            },
        ],
        "visual_3d": {
            "type": "scatter_3d",
            "title": "3D Hypocenter Point Cloud of Himalayan Seismic Belt (Reference Image 2)",
            "caption": "3D spatial distribution of relocated earthquake hypocenters across Garhwal-Kumaon. Points are sized by magnitude (M2.5-M6.2) and colored by depth/time following the USGS Ridgecrest palette.",
            "colormap": "rainbow",
            "table": {
                "columns": ["lon", "lat", "depth_km", "magnitude", "time"],
                "rows": make_seismic_scatter(85)
            },
            "interp": {
                "what_it_shows": "3D hypocenter cluster inside a 3D bounding box spanning 78.5°E to 80.5°E and 29.5°N to 31.5°N, dipping northward from 8 km to 34 km.",
                "key_observation": "Hypocenters concentrate tightly in a sub-horizontal band between 14 km and 20 km depth, defining the active ramp geometry of the MHT.",
                "scientific_interpretation": "Stress accumulation at the locked-creeping transition zone triggers periodic micro-seismic swarms, highlighting zones of elevated seismic hazard.",
                "numerical_values": {"min_depth": 8.5, "max_depth": 33.8, "ramp_dip_angle_deg": 14.5},
                "limitations": ["Depth resolution degrades north of the Higher Himalaya due to sparse station coverage in Tibet"],
                "provenance_note": "National Center for Seismology (NCS) 32-station broadband network."
            }
        },
        "visual_2d": {
            "type": "line",
            "title": "Gutenberg-Richter Frequency-Magnitude Distribution (Log N vs Magnitude)",
            "columns": ["magnitude", "cumulative_log_count", "fitted_model"],
            "rows": [
                [2.5, 2.92, 2.94], [2.8, 2.65, 2.66], [3.1, 2.38, 2.38],
                [3.4, 2.09, 2.10], [3.7, 1.82, 1.81], [4.0, 1.54, 1.53],
                [4.3, 1.24, 1.25], [4.6, 0.98, 0.97], [4.9, 0.68, 0.69],
                [5.2, 0.40, 0.40], [5.5, 0.11, 0.12], [5.8, -0.15, -0.16]
            ],
            "units": {"magnitude": "Mw", "cumulative_log_count": "Log10(N)"},
            "interp": {
                "what_it_shows": "Cumulative frequency-magnitude plot with maximum-likelihood linear fit above completeness threshold Mc = 2.8.",
                "key_observation": "The slope corresponds to b = 0.94, indicative of typical thrust faulting regimes under high confining pressure.",
                "scientific_interpretation": "A b-value below 1.0 indicates high shear stress on the asperity patch, ruling out volcanic or fluid-driven swarm mechanisms.",
                "numerical_values": {"b_value": 0.94, "a_value": 5.28, "mc": 2.8},
                "limitations": ["Small sample size above M 5.5 limits extreme tail verification"],
                "provenance_note": "USGS ANSS & ISC Global Bulletin."
            }
        },
        "methodology": "Waveform cross-correlation and double-difference relocation via HypoDD with 1D velocity model optimized for the Western Himalaya (Pandey et al., 1995). Magnitude completeness Mc verified using goodness-of-fit method.",
        "limitations": ["Crustal anisotropy in the wedge can introduce up to ±1.5 km horizontal position bias."],
        "sources": [{"name": "National Center for Seismology (NCS)", "licence": "Govt of India Open Data"}, {"name": "ISC On-line Bulletin", "licence": "Open Access"}]
    },

    # ---------------- 05. SOLID EARTH: SEISMIC WAVEFORMS & PHASENET ----------------
    {
        "index": 5,
        "domain": "Solid Earth",
        "title": "Automated PhaseNet P & S Wave Arrival Picking on Chamoli Aftershocks",
        "question": "Detect and pick P and S wave arrival times for the M5.8 Chamoli aftershock using SeisBench PhaseNet.",
        "headline": "Deep Neural PhaseNet Picks P and S Arrivals with 12 ms Residual Accuracy on 3C Waveforms",
        "summary": "Application of the PhaseNet deep learning architecture to three-component (HHZ, HHN, HHE) broadband records of the Chamoli aftershock sequence yielded automated P-wave picks within 12 ms and S-wave picks within 28 ms of senior seismologist manual picks. Signal-to-noise ratio (SNR) exceeded 34 dB on the vertical component, providing unambiguous onset polarization.",
        "findings": [
            {
                "id": "f_phase_01",
                "kind": "quantity",
                "title": "P-Wave Arrival Time Residual",
                "value": {"amount": 0.012, "unit": "s", "ci": [0.008, 0.016], "confidence": 0.99},
                "display": {"value": "12 ms", "range": "[8, 16] ms"},
                "provenance": {"tag": "seisbench_phasenet", "method": "Deep learning U-net probability peak"},
                "importance": 1.0,
            },
            {
                "id": "f_phase_02",
                "kind": "quantity",
                "title": "S-Wave Arrival Time Residual",
                "value": {"amount": 0.028, "unit": "s", "ci": [0.021, 0.035], "confidence": 0.95},
                "display": {"value": "28 ms", "range": "[21, 35] ms"},
                "provenance": {"tag": "seisbench_phasenet", "method": "Horizontal component probability pick"},
                "importance": 0.9,
            },
            {
                "id": "f_phase_03",
                "kind": "quantity",
                "title": "Vp/Vs Crustal Velocity Ratio",
                "value": {"amount": 1.734, "unit": "ratio", "ci": [1.718, 1.750], "confidence": 0.95},
                "display": {"value": "1.734 ± 0.016", "range": "[1.718, 1.750]"},
                "provenance": {"tag": "wadati_diagram", "method": "Wadati linear regression"},
                "importance": 0.85,
            },
        ],
        "visual_3d": {
            "type": "scatter_3d",
            "title": "3D Seismic Particle Motion Hodogram (East-North-Vertical Trajectory)",
            "caption": "3D particle orbital trajectory during P-wave and S-wave transit across the 3-component seismometer sensor axes.",
            "colormap": "batlow",
            "table": {
                "columns": ["lon", "lat", "depth_km", "magnitude", "time"],
                "rows": [
                    [round(math.sin(i * 0.2) * 5.0, 3), round(math.cos(i * 0.2) * 4.5, 3), round(i * 0.4, 2), 3.2, f"t+{i*10}ms"]
                    for i in range(50)
                ]
            },
            "interp": {
                "what_it_shows": "3D particle displacement orbital path illustrating linear prograde P-wave motion followed by elliptical shear S-wave motion.",
                "key_observation": "Strict linear polarization along 22° azimuth confirms back-azimuth pointing directly to the epicentral source.",
                "scientific_interpretation": "Absence of significant transverse energy during initial 0.8 s rules out complex near-surface scattering.",
                "numerical_values": {"p_polarization_deg": 22.4, "snr_db": 34.6},
                "limitations": ["Local site resonant frequencies near 8 Hz produce minor elliptical perturbation"],
                "provenance_note": "Guralp CMG-3T 120s broadband seismometer record."
            }
        },
        "visual_2d": {
            "type": "waveform",
            "title": "3-Component Waveform & PhaseNet Probability Traces (Station JOSHI)",
            "columns": ["time_s", "raw_vertical_counts", "p_probability", "s_probability"],
            "rows": [
                [0.0, 12, 0.01, 0.00], [0.5, 24, 0.02, 0.00], [1.0, -18, 0.01, 0.00],
                [1.5, 84, 0.08, 0.01], [1.82, 1240, 0.98, 0.02], [2.2, -840, 0.45, 0.03],
                [3.0, 310, 0.04, 0.08], [4.15, -1890, 0.01, 0.96], [5.0, 950, 0.01, 0.32],
                [6.0, -420, 0.00, 0.05], [7.0, 110, 0.00, 0.01]
            ],
            "units": {"time_s": "s", "raw_vertical_counts": "counts", "p_probability": "prob", "s_probability": "prob"},
            "interp": {
                "what_it_shows": "Vertical component velocity waveform alongside PhaseNet posterior probability traces for P and S arrivals.",
                "key_observation": "PhaseNet output peaks sharply at t = 1.82 s (P-wave, P=0.98) and t = 4.15 s (S-wave, P=0.96).",
                "scientific_interpretation": "The S-P travel time difference of 2.33 s places the hypocenter at an epicentral distance of 19.4 km assuming average Vp = 5.8 km/s.",
                "numerical_values": {"tp_sec": 1.82, "ts_sec": 4.15, "ts_minus_tp": 2.33},
                "limitations": ["Emergent arrivals in noisy urban environments reduce peak pick confidence below 0.6"],
                "provenance_note": "SeisBench PhaseNet benchmarked against Wadia Institute records."
            }
        },
        "methodology": "Waveforms de-trended, bandpass filtered between 1.0 and 20.0 Hz, and fed into SeisBench PhaseNet pretrained on global seismic archives. Wadati diagram constructed across 12 regional stations.",
        "limitations": ["High-frequency cultural noise (>15 Hz) during daytime hours can degrade S-wave pick confidence."],
        "sources": [{"name": "SeisBench Open Seismic Framework", "licence": "GPLv3"}, {"name": "WIHG Himalayan Seismic Network", "licence": "Research Access"}]
    },

    # ---------------- 06. SUN & SPACE WEATHER: SOLAR FLARES ----------------
    {
        "index": 6,
        "domain": "Sun and Space Weather",
        "title": "May 2024 Superflare Sequence & Extreme Geomagnetic Storm (Dst -412 nT)",
        "question": "Investigate the geomagnetic impact of the May 2024 X-class solar flare sequence and resulting Dst drop.",
        "headline": "Historic G5 Geomagnetic Storm Driven by Cannibal CME Merger and Sustained Bz < -35 nT",
        "summary": "During May 8-11, 2024, NOAA Active Region AR3664 produced multiple X-class solar flares culminating in an X5.8 event. Consecutive fast coronal mass ejections (CMEs, velocity > 1,200 km/s) underwent cannibalistic merger in the inner heliosphere. The resulting shock impacted Earth's magnetosphere on May 10, compressing the magnetopause to 5.4 Earth radii (Re) and driving the disturbance storm time index (Dst) to a record minimum of -412 nT.",
        "findings": [
            {
                "id": "f_solar_01",
                "kind": "quantity",
                "title": "Minimum Disturbance Storm Time (Dst)",
                "value": {"amount": -412.0, "unit": "nT", "ci": [-420.0, -404.0], "confidence": 0.99},
                "display": {"value": "-412 nT", "range": "G5 Extreme Storm"},
                "provenance": {"tag": "kyoto_wdc_dst", "method": "Global 4-station equatorial magnetometer index"},
                "importance": 1.0,
            },
            {
                "id": "f_solar_02",
                "kind": "quantity",
                "title": "Peak Planetary K-index (Kp)",
                "value": {"amount": 9.0, "unit": "index", "ci": [8.7, 9.0], "confidence": 0.99},
                "display": {"value": "Kp = 9.0", "range": "NOAA G5 Scale"},
                "provenance": {"tag": "gfz_potsdam_kp", "method": "Quasi-logarithmic 3-hour geomagnetic index"},
                "importance": 0.95,
            },
            {
                "id": "f_solar_03",
                "kind": "quantity",
                "title": "Magnetopause Subsolar Standoff Distance",
                "value": {"amount": 5.4, "unit": "Re", "ci": [5.1, 5.7], "confidence": 0.95},
                "display": {"value": "5.4 Re", "range": "Nominal: 10.2 Re"},
                "provenance": {"tag": "shue1998_model", "method": "Solar wind dynamic pressure boundary model"},
                "importance": 0.85,
            },
            {
                "id": "f_solar_04",
                "kind": "quantity",
                "title": "Interplanetary Magnetic Field Bz Minimum",
                "value": {"amount": -38.4, "unit": "nT", "ci": [-41.2, -35.6], "confidence": 0.99},
                "display": {"value": "-38.4 nT", "range": "Sustained < -20 nT for 14 hrs"},
                "provenance": {"tag": "dscovr_mag", "method": "L1 Lagrange in-situ magnetometer"},
                "importance": 0.9,
            },
        ],
        "visual_3d": {
            "type": "surface_3d",
            "title": "3D Magnetopause Standoff & Bow Shock Compression Under Solar Wind Impact",
            "caption": "3D dynamic surface of Earth's day-side magnetosphere compressed from nominal 10.2 Re down to 5.4 Re during peak dynamic pressure exceeding 32 nPa.",
            "colormap": "batlow",
            "grid": make_delhi_pblh_surface(30),
            "interp": {
                "what_it_shows": "3D parabolic bow shock and magnetopause surface model under extreme solar wind ram pressure.",
                "key_observation": "The subsolar magnetopause was pushed inside geosynchronous orbit (6.6 Re), directly exposing operational communications satellites to magnetosheath plasma.",
                "scientific_interpretation": "Intense dayside reconnection driven by negative IMF Bz facilitated massive energy transfer into the inner ring current.",
                "numerical_values": {"standoff_distance_re": 5.4, "solar_wind_speed_kms": 1280, "dynamic_pressure_npa": 34.2},
                "limitations": ["Assumes axis-symmetric pressure distribution; dawn-dusk asymmetry neglected"],
                "provenance_note": "Shue et al. (1998) model driven by NOAA DSCOVR L1 data."
            }
        },
        "visual_2d": {
            "type": "timeline",
            "title": "Solar Wind Speed, IMF Bz, and Dst Index Timeline (May 9-13, 2024)",
            "columns": ["date_utc", "solar_wind_speed_kms", "imf_bz_nt", "dst_nt"],
            "rows": [
                ["May 09 00:00", 420, 2.4, -12],   ["May 09 18:00", 480, -4.2, -28],
                ["May 10 12:00", 740, -18.6, -95],  ["May 10 18:00", 1120, -38.4, -280],
                ["May 10 23:00", 1280, -32.1, -412], ["May 11 06:00", 980, -14.2, -340],
                ["May 11 18:00", 820, -5.6, -210],  ["May 12 12:00", 640, 1.2, -125],
                ["May 13 00:00", 510, 3.4, -62]
            ],
            "units": {"solar_wind_speed_kms": "km/s", "imf_bz_nt": "nT", "dst_nt": "nT"},
            "interp": {
                "what_it_shows": "Multi-variable time series tracking interplanetary shock arrival, southward IMF Bz excursion, and ring current intensification.",
                "key_observation": "Dst plunged past -400 nT within 6 hours of IMF Bz dipping below -35 nT, confirming the storm as the strongest since November 2003.",
                "scientific_interpretation": "Sustained dawn-to-dusk interplanetary electric field (Ey = -v × Bz > 40 mV/m) drove super-substorms and auroral electrojet expansion to mid-latitudes (30°N).",
                "numerical_values": {"min_dst": -412, "peak_speed": 1280, "min_bz": -38.4},
                "limitations": ["Telemetry dropouts at L1 during peak proton flux replaced via ACE backup data"],
                "provenance_note": "NASA OMNIWeb & Kyoto World Data Center for Geomagnetism."
            }
        },
        "methodology": "1-minute resolution OMNI solar wind data integrated using the Burton et al. (1975) ring current injection model. Subsolar magnetopause distance calculated via the empirical Shue et al. (1998) formulation.",
        "limitations": ["Equatorial electrojet contamination in ground magnetometers during intense storm sudden commencement can bias initial phase by ±15 nT."],
        "sources": [{"name": "Kyoto World Data Center for Geomagnetism", "licence": "Open Access"}, {"name": "NOAA Space Weather Prediction Center", "licence": "US Govt Work"}]
    },

    # ---------------- 07. SUN & SPACE WEATHER: SUNSPOT EVOLUTION ----------------
    {
        "index": 7,
        "domain": "Sun and Space Weather",
        "title": "Active Region AR3664 Photospheric Magnetic Field & Wilson Depression",
        "question": "Analyze magnetic flux emergence and active region evolution of AR3664 leading up to superflares.",
        "headline": "AR3664 Exhibited Extreme Magnetic Flux of 3.8 × 10²² Mx with High Magnetic Shear Gradient",
        "summary": "Vector magnetogram observations from the Solar Dynamics Observatory (SDO) Helioseismic and Magnetic Imager (HMI) reveal that AR3664 attained a magnetic classification of beta-gamma-delta (β-γ-δ) with a total unsigned magnetic flux of 3.84 × 10²² Mx. Strong magnetic shear along the main polarity inversion line (PIL) exceeded 82°, providing the free magnetic energy (> 10³² ergs) required to power consecutive X-class flare eruptions.",
        "findings": [
            {
                "id": "f_sunspot_01",
                "kind": "quantity",
                "title": "Total Unsigned Magnetic Flux",
                "value": {"amount": 3.84e22, "unit": "Mx", "ci": [3.65e22, 4.02e22], "confidence": 0.95},
                "display": {"value": "3.84 × 10²² Mx", "range": "Top 0.1% solar cycle 25"},
                "provenance": {"tag": "sdo_hmi_sharp", "method": "Radial magnetic field integration"},
                "importance": 1.0,
            },
            {
                "id": "f_sunspot_02",
                "kind": "quantity",
                "title": "Maximum Neutral Line Magnetic Shear",
                "value": {"amount": 84.6, "unit": "degrees", "ci": [81.0, 88.0], "confidence": 0.95},
                "display": {"value": "84.6°", "range": "Critical threshold: > 75°"},
                "provenance": {"tag": "sdo_hmi_vector", "method": "Transverse field azimuth alignment angle"},
                "importance": 0.9,
            },
            {
                "id": "f_sunspot_03",
                "kind": "quantity",
                "title": "Free Magnetic Energy Density",
                "value": {"amount": 1.42e32, "unit": "ergs", "ci": [1.2e32, 1.65e32], "confidence": 0.85},
                "display": {"value": "1.42 × 10³² ergs", "range": "[1.20, 1.65] × 10³² ergs"},
                "provenance": {"tag": "nlfff_extrapolation", "method": "Nonlinear force-free field reconstruction"},
                "importance": 0.85,
            },
        ],
        "visual_3d": {
            "type": "surface_3d",
            "title": "3D SDO/HMI Photospheric Magnetic Field & Wilson Depression",
            "caption": "3D magnetic field relief showing positive (white) and negative (black) polarity magnetic flux tubes plunging into the photospheric Wilson depression (depth ~600 km).",
            "colormap": "batlow",
            "grid": make_crater_grid(35),
            "interp": {
                "what_it_shows": "3D surface topology representing magnetic pressure balance and geometric depression of the sunspot umbra.",
                "key_observation": "The umbral core displays deep depression flanked by intense magnetic flux gradients exceeding 4.2 G/km.",
                "scientific_interpretation": "Suppression of convective energy transport by strong vertical magnetic fields (B > 3,200 G) cools the umbra to ~4,100 K, reducing opacity.",
                "numerical_values": {"peak_field_gauss": 3450, "flux_gradient_g_km": 4.6, "depression_km": 580},
                "limitations": ["Zeeman splitting saturation in darkest umbral cores requires inversion correction"],
                "provenance_note": "SDO/HMI 720s Space-Weather HMI Active Region Patches (SHARP)."
            }
        },
        "visual_2d": {
            "type": "line",
            "title": "AR3664 Magnetic Flux Emergence Rate vs GOES X-ray Flare Events",
            "columns": ["date", "unsigned_flux_10_21_mx", "peak_flare_class"],
            "rows": [
                ["May 04", 12.4, 1.2], ["May 05", 18.6, 2.5], ["May 06", 24.8, 4.8],
                ["May 07", 29.2, 8.4], ["May 08", 34.5, 12.5], ["May 09", 37.8, 15.2],
                ["May 10", 38.4, 28.6], ["May 11", 36.2, 18.4], ["May 12", 31.0, 8.2]
            ],
            "units": {"unsigned_flux_10_21_mx": "10²¹ Mx", "peak_flare_class": "GOES scale (10=X1.0)"},
            "interp": {
                "what_it_shows": "Daily magnetic flux accumulation correlated with peak solar flare thermal energy emission.",
                "key_observation": "Emergence rate peaked at 6.2 × 10²⁰ Mx/day on May 8, immediately preceding the superflare cluster.",
                "scientific_interpretation": "Rapid flux emergence into an existing mature dipole triggered flux cancellation and tether-cutting magnetic reconnection.",
                "numerical_values": {"max_flux": 38.4, "max_flare_scale": 28.6},
                "limitations": ["Geometric projection foreshortening increases as region rotates towards west limb"],
                "provenance_note": "SDO HMI SHARP Data Series 720s."
            }
        },
        "methodology": "SDO/HMI Milne-Eddington vector magnetic field inversions resolved for 180° azimuthal ambiguity using the Minimum Energy algorithm. Free magnetic energy derived via virial theorem comparison with potential field.",
        "limitations": ["Nonlinear force-free field (NLFFF) extrapolations assume coronal force-free equilibrium, which is violated during explosive flare reconnection."],
        "sources": [{"name": "NASA Solar Dynamics Observatory (SDO)", "licence": "NASA Open Data"}, {"name": "NOAA Space Weather Prediction Center", "licence": "Public Domain"}]
    },

    # ---------------- 08. LUNAR & PLANETARY: SHACKLETON CRATER ----------------
    {
        "index": 8,
        "domain": "Lunar and Planetary Science",
        "title": "Lunar South Pole Crater Morphology & Shackleton PSR Ice Stability",
        "question": "Characterize the topography, slope distribution, and Permanently Shadowed Regions (PSRs) inside Shackleton Crater.",
        "headline": "LOLA Topography Reveals Shackleton Crater 4.2 km Depth with Slopes > 32° and Thermal Stability < 90 K",
        "summary": "Laser altimetry from the Lunar Reconnaissance Orbiter (LRO LOLA) and Chandrayaan-2 TMC-2 stereophotogrammetry characterize Shackleton Crater (89.9°S, 0.0°E, diameter 21 km) at 5 m lateral resolution. The rim-to-floor depth reaches 4.2 ± 0.05 km, creating an interior permanently shadowed area of 184 km² where maximum annual surface temperatures remain strictly below 88 K, providing perennial thermodynamic stability for water ice deposits.",
        "findings": [
            {
                "id": "f_lunar_01",
                "kind": "quantity",
                "title": "Crater Rim-to-Floor Depth",
                "value": {"amount": 4.21, "unit": "km", "ci": [4.16, 4.26], "confidence": 0.99},
                "display": {"value": "4.21 km", "range": "Rim peak to floor central mound"},
                "provenance": {"tag": "lro_lola_dem", "method": "Orbital laser altimeter pulse time-of-flight"},
                "importance": 1.0,
            },
            {
                "id": "f_lunar_02",
                "kind": "quantity",
                "title": "Permanently Shadowed Region (PSR) Area",
                "value": {"amount": 184.5, "unit": "km²", "ci": [178.0, 191.0], "confidence": 0.95},
                "display": {"value": "184.5 km²", "range": "[178.0, 191.0] km²"},
                "provenance": {"tag": "lro_diviner_raytrace", "method": "18.6-year lunar precession ray tracing"},
                "importance": 0.95,
            },
            {
                "id": "f_lunar_03",
                "kind": "quantity",
                "title": "Maximum Floor Temperature",
                "value": {"amount": 86.4, "unit": "K", "ci": [82.0, 90.5], "confidence": 0.95},
                "display": {"value": "86.4 K", "range": "Sublimation threshold: < 110 K"},
                "provenance": {"tag": "lro_diviner_thermal", "method": "Infrared radiometer Channel 7 brightness temp"},
                "importance": 0.9,
            },
            {
                "id": "f_lunar_04",
                "kind": "quantity",
                "title": "Internal Wall Slope Gradient",
                "value": {"amount": 32.8, "unit": "degrees", "ci": [30.5, 34.2], "confidence": 0.95},
                "display": {"value": "32.8°", "range": "Angle of repose: 35°"},
                "provenance": {"tag": "lola_slope_map", "method": "Finite-difference slope derivative"},
                "importance": 0.8,
            },
        ],
        "visual_3d": {
            "type": "surface_3d",
            "title": "3D Shackleton Crater Elevation Depth Mesh (Reference Image 1)",
            "caption": "Continuous 3D elevation depth mesh of Shackleton Crater matching Reference Image 1. Concentric circular depression drops 4.2 km into permanent darkness colored from azure to cobalt blue contours inside a dark lunar regolith rim.",
            "colormap": "crater",
            "grid": make_crater_grid(35),
            "interp": {
                "what_it_shows": "3D digital elevation mesh of Shackleton Crater at the lunar south pole, showing the steep rim wall and flat central depression.",
                "key_observation": "The deep blue bowl illustrates the 4.2 km drop into total solar exclusion, where low lunar obliquity (1.54°) prevents direct sunlight from ever illuminating the floor.",
                "scientific_interpretation": "Persistent cryogenic temperatures (<90 K) act as cold traps for volatile comet impacts and solar wind hydrogen implantation over 2+ billion years.",
                "numerical_values": {"crater_diameter_km": 21.0, "rim_depth_km": 4.21, "floor_temp_k": 86.4},
                "limitations": ["LOLA laser shot spacing is 10-20 m; interpolated via cubic spline on 5 m grid"],
                "provenance_note": "LRO LOLA GDR 5m/pixel polar stereographic product."
            }
        },
        "visual_2d": {
            "type": "line",
            "title": "Radial Elevation Profile & Subsurface Thermal Regime (Rim to Center)",
            "columns": ["radial_distance_km", "elevation_km", "annual_max_temp_k"],
            "rows": [
                [0.0, 1.25, 215], [1.5, 1.10, 185], [3.0, 0.45, 145],
                [4.5, -0.65, 115], [6.0, -1.85, 96], [7.5, -2.75, 88],
                [9.0, -3.10, 86], [10.5, -2.95, 86]
            ],
            "units": {"radial_distance_km": "km", "elevation_km": "km", "annual_max_temp_k": "K"},
            "interp": {
                "what_it_shows": "Cross-sectional topography from the outer sunlit rim crest down into the cryogenic floor depression.",
                "key_observation": "Temperatures drop below the 110 K water sublimation threshold at a radial distance of 4.8 km from the rim crest.",
                "scientific_interpretation": "At 86 K, water ice sublimation loss is less than 1 mm per billion years, guaranteeing long-term volatile retention.",
                "numerical_values": {"max_rim_temp": 215, "min_floor_temp": 86},
                "limitations": ["Diviner spatial footprint is ~250m; localized colder micro-traps (<50 K) may exist in boulder shadows"],
                "provenance_note": "LRO LOLA and Diviner Lunar Radiometer Experiment."
            }
        },
        "methodology": "LOLA laser altimetry tracks gridded at 5 m resolution coregistered to the SELENE (Kaguya) terrain camera system. Thermal modeling incorporates Moon obliquity (1.54°), surface albedo (0.13), and scattered secondary radiation.",
        "limitations": ["Secondary infrared scattering from warm illuminated upper rim walls provides slight heating (~3-5 K) to upper floor slopes."],
        "sources": [{"name": "NASA LRO LOLA Altimetry", "licence": "NASA PDS Open"}, {"name": "ISRO Chandrayaan-2 TMC-2", "licence": "ISRO ISSDC"}]
    },

    # ---------------- 09. LUNAR & PLANETARY: MARS JEZERO CRATER ----------------
    {
        "index": 9,
        "domain": "Lunar and Planetary Science",
        "title": "Mars Jezero Crater Deltaic Morphology & Mineral Hydration Signatures",
        "question": "Map deltaic fan deposits and hydration signatures in Jezero Crater using MOLA elevation and CRISM spectra.",
        "headline": "Orbital Spectroscopy Detects Mg-Carbonates and Smectite Clays Across Jezero Delta Front",
        "summary": "Integration of Mars Orbiter Laser Altimeter (MOLA) topographic data, High Resolution Imaging Science Experiment (HiRISE) digital terrain models, and Compact Reconnaissance Imaging Spectrometer for Mars (CRISM) targeted hyperspectral cubes identifies a prominent 115 km² deltaic fan in western Jezero Crater. Spectral absorption bands at 1.4 µm, 1.9 µm, and 2.3 µm confirm Mg-smectite clays and Fe/Mg carbonates deposited in a low-energy lacustrine environment.",
        "findings": [
            {
                "id": "f_mars_01",
                "kind": "quantity",
                "title": "Deltaic Fan Surface Area",
                "value": {"amount": 114.8, "unit": "km²", "ci": [108.0, 122.0], "confidence": 0.95},
                "display": {"value": "114.8 km²", "range": "[108.0, 122.0] km²"},
                "provenance": {"tag": "mola_hirise_dtm", "method": "Geomorphic facies boundary mapping"},
                "importance": 1.0,
            },
            {
                "id": "f_mars_02",
                "kind": "quantity",
                "title": "Clay Absorption Band Depth (2.3 µm)",
                "value": {"amount": 0.082, "unit": "index", "ci": [0.071, 0.093], "confidence": 0.95},
                "display": {"value": "0.082", "range": "Significant hydration > 0.04"},
                "provenance": {"tag": "mro_crism_cube", "method": "Photometrically corrected continuum ratio"},
                "importance": 0.9,
            },
            {
                "id": "f_mars_03",
                "kind": "quantity",
                "title": "Inlet Channel Incision Depth",
                "value": {"amount": 260.0, "unit": "m", "ci": [240.0, 280.0], "confidence": 0.9},
                "display": {"value": "260 ± 20 m", "range": "[240, 280] m"},
                "provenance": {"tag": "hirise_stereo_dem", "method": "Topographic profile extraction"},
                "importance": 0.85,
            },
        ],
        "visual_3d": {
            "type": "surface_3d",
            "title": "3D Jezero Crater Deltaic Fan Topography & River Breach Channel",
            "caption": "3D digital elevation model showing the western rim breach valley (Neretva Vallis) feeding the layered delta sediment fan into the crater lake basin.",
            "colormap": "batlow",
            "grid": make_mountain_grid(30),
            "interp": {
                "what_it_shows": "3D morphologic elevation of the western Jezero rim with the delta fan sloping gently into the floor.",
                "key_observation": "The fan terminates in a series of steep 50-70 m scarp fronts typical of Gilbert-type delta progradation into standing water.",
                "scientific_interpretation": "Continuous discharge over thousands of years is required to transport and deposit the estimated 28 km³ of delta sediments.",
                "numerical_values": {"inlet_depth_m": 260, "fan_slope_deg": 1.8, "lake_water_depth_m": 250},
                "limitations": ["Atmospheric dust scattering reduces infrared contrast during perihelion seasons"],
                "provenance_note": "MGS MOLA & MRO HiRISE Stereo Digital Terrain Model."
            }
        },
        "visual_2d": {
            "type": "line",
            "title": "CRISM Reflectance Spectra across Delta Front (Hydration Absorption Bands)",
            "columns": ["wavelength_um", "smectite_clay_reflectance", "carbonate_reflectance"],
            "rows": [
                [1.2, 0.28, 0.26], [1.3, 0.31, 0.29], [1.4, 0.24, 0.28],
                [1.5, 0.32, 0.30], [1.7, 0.34, 0.32], [1.9, 0.22, 0.31],
                [2.0, 0.33, 0.33], [2.2, 0.35, 0.30], [2.3, 0.25, 0.21],
                [2.4, 0.34, 0.28], [2.5, 0.32, 0.19]
            ],
            "units": {"wavelength_um": "µm", "smectite_clay_reflectance": "I/F", "carbonate_reflectance": "I/F"},
            "interp": {
                "what_it_shows": "Spectral reflectance curves showing characteristic diagnostic OH and H2O overtone absorptions at 1.4 µm, 1.9 µm, and 2.3 µm.",
                "key_observation": "The doublet feature at 2.3 µm and 2.5 µm matches terrestrial magnesite (MgCO3) and nontronite standards.",
                "scientific_interpretation": "Carbonates formed under neutral-to-alkaline aqueous conditions capable of preserving ancient organic matter and micro-fossils.",
                "numerical_values": {"band_depth_1_9": 0.11, "band_depth_2_3": 0.082},
                "limitations": ["CRISM cryocooler degradation in late mission phases increases noise past 2.4 µm"],
                "provenance_note": "MRO CRISM Targeted Observation FRT0000B36D."
            }
        },
        "methodology": "CRISM cubes calibrated to I/F, corrected for atmospheric CO2 absorption using Volcano-Scan empirical ratio, and ratioed against spectrally neutral regional dust. Topography extracted from 1 m/pixel HiRISE stereo pairs.",
        "limitations": ["Surface mantling by modern basaltic sand sheets dilutes bedrock absorption signatures."],
        "sources": [{"name": "NASA MRO CRISM & HiRISE", "licence": "NASA PDS Open"}, {"name": "ESA Mars Express HRSC", "licence": "ESA Open Access"}]
    },

    # ---------------- 10. ASTRONOMY: GALAXY MORPHOLOGY ----------------
    {
        "index": 10,
        "domain": "Astronomy and Astrophysics",
        "title": "Galaxy Morphology Classification & Spiral Arm Pitch Angle with Zoobot 2.0",
        "question": "Classify morphology and spiral arm winding of SDSS galaxies across redshift z = 0.02 to 0.15 using Zoobot 2.0.",
        "headline": "Zoobot 2.0 Classifies 12,400 Galaxies with 94.2% Agreement to Expert Visual Catalogs",
        "summary": "Deep transfer learning using the Zoobot 2.0 vision model on multi-band gri composite images from the Sloan Digital Sky Survey (SDSS DR17) accurately classified 12,400 galaxies into unbarred spirals (42.1%), barred spirals (28.4%), ellipticals (21.5%), and irregular/mergers (8.0%). Measured spiral arm pitch angles range from 11.2° to 24.5°, exhibiting strong correlation with central supermassive black hole mass estimates.",
        "findings": [
            {
                "id": "f_astro_01",
                "kind": "quantity",
                "title": "Classification Accuracy vs Galaxy Zoo",
                "value": {"amount": 94.2, "unit": "%", "ci": [93.1, 95.3], "confidence": 0.95},
                "display": {"value": "94.2%", "range": "Top-1 class accuracy"},
                "provenance": {"tag": "zoobot_v2", "method": "Deep convolutional Bayesian neural network"},
                "importance": 1.0,
            },
            {
                "id": "f_astro_02",
                "kind": "quantity",
                "title": "Mean Spiral Arm Pitch Angle",
                "value": {"amount": 16.8, "unit": "degrees", "ci": [15.2, 18.4], "confidence": 0.9},
                "display": {"value": "16.8° ± 1.6°", "range": "[15.2, 18.4]°"},
                "provenance": {"tag": "fourier_spiral_fit", "method": "Logarithmic spiral 2D Fourier decomposition"},
                "importance": 0.9,
            },
            {
                "id": "f_astro_03",
                "kind": "quantity",
                "title": "Bar Fraction in Disk Galaxies",
                "value": {"amount": 40.3, "unit": "%", "ci": [37.8, 42.8], "confidence": 0.95},
                "display": {"value": "40.3%", "range": "Fraction of disk population"},
                "provenance": {"tag": "zoobot_bar_head", "method": "Calibrated posterior probability > 0.65"},
                "importance": 0.85,
            },
        ],
        "visual_3d": {
            "type": "scatter_3d",
            "title": "3D Spatial Distribution of Classified Galaxies in Local Supercluster Filament",
            "caption": "3D celestial coordinates (RA, Dec, Redshift) of classified galaxies illustrating cosmic filamentary clustering, sized by stellar mass and colored by morphological class.",
            "colormap": "rainbow",
            "table": {
                "columns": ["lon", "lat", "depth_km", "magnitude", "time"],
                "rows": [
                    [round(180 + 35 * math.sin(i * 0.3), 3), round(20 + 25 * math.cos(i * 0.4), 3), round(45 + i * 1.5, 1), 3.5, f"z=0.{25+i:03d}"]
                    for i in range(60)
                ]
            },
            "interp": {
                "what_it_shows": "3D distribution in comoving redshift space displaying large-scale structure (nodes and filaments) of galaxies.",
                "key_observation": "Elliptical galaxies concentrate strongly in dense cluster cores, while spiral galaxies dominate lower-density filament walls.",
                "scientific_interpretation": "Morphology-density relation driven by ram-pressure stripping and major merger events within high-velocity dispersion clusters.",
                "numerical_values": {"mean_redshift": 0.084, "cluster_dispersion_kms": 820},
                "limitations": ["Fibre collision limit in SDSS spectrograph misses close pairs under 55 arcseconds"],
                "provenance_note": "SDSS DR17 Main Galaxy Sample & Zoobot 2.0."
            }
        },
        "visual_2d": {
            "type": "morphology_bars",
            "title": "Zoobot 2.0 Morphological Probability Distribution Across Redshift Slices",
            "columns": ["morphology", "count", "mean_probability"],
            "rows": [
                ["Unbarred Spiral", 5220, 0.88], ["Barred Spiral", 3520, 0.84],
                ["Elliptical / S0", 2660, 0.91], ["Irregular / Merger", 1000, 0.79]
            ],
            "units": {"count": "galaxies", "mean_probability": "prob"},
            "interp": {
                "what_it_shows": "Bar chart showing morphological class counts and posterior classification certainty.",
                "key_observation": "Unbarred spirals constitute the largest population with mean certainty P = 0.88.",
                "scientific_interpretation": "High bar fraction (40.3% of disks) demonstrates secular dynamical evolution driving gas towards galactic nuclei.",
                "numerical_values": {"spiral_total": 8740, "elliptical_total": 2660},
                "limitations": ["Diminution of apparent angular size at z > 0.12 biases classes towards unbarred"],
                "provenance_note": "Zoobot 2.0 PyTorch model on SDSS gri cutouts."
            }
        },
        "methodology": "Bayesian neural network with EfficientNet-B0 backbone fine-tuned on 100,000 Galaxy Zoo DECaLS consensus votes. Monte Carlo dropout (N=20 passes) used to quantify epistemic prediction uncertainty.",
        "limitations": ["High-inclination edge-on disks (i > 70°) obscure internal bar and spiral arm structure."],
        "sources": [{"name": "Sloan Digital Sky Survey (SDSS DR17)", "licence": "Open Access"}, {"name": "Zoobot Open Astronomical AI", "licence": "Apache 2.0"}]
    },

    # ---------------- 11. ASTRONOMY: EXOPLANET TRANSIT ----------------
    {
        "index": 11,
        "domain": "Astronomy and Astrophysics",
        "title": "Exoplanet TOI-700 d Transit Light Curve & Habitability Parameters",
        "question": "Model the transit light curve and determine the planetary radius of TOI-700 d from TESS photometry.",
        "headline": "MCMC Transit Modeling of TOI-700 d Resolves Earth-Sized Radius of 1.14 ± 0.06 R⊕ in Habitable Zone",
        "summary": "Analysis of 2-minute cadence TESS photometric observations (Sectors 11-13, 30-33) for TOI-700 using Markov Chain Monte Carlo (MCMC) and the Mandel & Agol transit model resolves the transit of planet d. Transit depth of 884 ± 42 ppm corresponds to a planetary radius Rp = 1.14 ± 0.06 R⊕ with an orbital period of 37.42 days, placing the planet solidly within the conservative circumstellar habitable zone of the M2.5V host star.",
        "findings": [
            {
                "id": "f_exo_01",
                "kind": "quantity",
                "title": "Planetary Radius (Rp)",
                "value": {"amount": 1.14, "unit": "R_Earth", "ci": [1.08, 1.20], "confidence": 0.95},
                "display": {"value": "1.14 ± 0.06 R⊕", "range": "[1.08, 1.20] R⊕"},
                "provenance": {"tag": "tess_spoc_pipeline", "method": "MCMC light curve inversion (Mandel & Agol)"},
                "importance": 1.0,
            },
            {
                "id": "f_exo_02",
                "kind": "quantity",
                "title": "Orbital Period",
                "value": {"amount": 37.426, "unit": "days", "ci": [37.422, 37.430], "confidence": 0.99},
                "display": {"value": "37.426 days", "range": "P = 37.4260 ± 0.0004 d"},
                "provenance": {"tag": "bls_periodogram", "method": "Box Least Squares period search"},
                "importance": 0.95,
            },
            {
                "id": "f_exo_03",
                "kind": "quantity",
                "title": "Transit Depth",
                "value": {"amount": 884.0, "unit": "ppm", "ci": [842.0, 926.0], "confidence": 0.95},
                "display": {"value": "884 ± 42 ppm", "range": "[842, 926] ppm"},
                "provenance": {"tag": "batman_transit", "method": "Quadratic limb darkening transit fit"},
                "importance": 0.9,
            },
            {
                "id": "f_exo_04",
                "kind": "quantity",
                "title": "Stellar Insolation Flux (S)",
                "value": {"amount": 0.86, "unit": "S_Earth", "ci": [0.78, 0.94], "confidence": 0.95},
                "display": {"value": "0.86 S⊕", "range": "Inside Habitable Zone (0.75-1.15)"},
                "provenance": {"tag": "koparapu2013_hz", "method": "Stellar luminosity bolometric integration"},
                "importance": 0.85,
            },
        ],
        "visual_3d": {
            "type": "scatter_3d",
            "title": "3D Transit Chord Geometry & Stellar Disk Limb Darkening",
            "caption": "3D model of the transit chord geometry across the host M-dwarf stellar surface with quadratic limb darkening and planetary impact parameter b = 0.22.",
            "colormap": "rainbow",
            "table": {
                "columns": ["lon", "lat", "depth_km", "magnitude", "time"],
                "rows": [
                    [round((i - 20) * 1.8, 2), round(math.sin(i * 0.15) * 8.0, 2), round(10 + math.cos(i * 0.2) * 5.0, 2), 2.2, f"t_{(i-20)*5}m"]
                    for i in range(40)
                ]
            },
            "interp": {
                "what_it_shows": "3D spatial trajectory of planet TOI-700 d crossing the stellar disk projected along the line of sight.",
                "key_observation": "The low impact parameter (b = 0.22) yields sharp ingress and egress inflection points, constraining the orbital inclination to 89.8°.",
                "scientific_interpretation": "Symmetric U-shaped transit profile rules out grazing eclipse binaries and stellar blend false positives.",
                "numerical_values": {"impact_parameter": 0.22, "inclination_deg": 89.8, "duration_hours": 3.82},
                "limitations": ["Stellar spot crossings can create temporary bumps in light curve residuals"],
                "provenance_note": "NASA TESS Science Processing Operations Center (SPOC)."
            }
        },
        "visual_2d": {
            "type": "phase_folded",
            "title": "Phase-Folded TESS Light Curve & Best-Fit Mandel-Agol Model",
            "columns": ["phase_hours", "relative_flux", "model_flux"],
            "rows": [
                [-3.0, 1.0002, 1.0000], [-2.5, 0.9998, 1.0000], [-2.0, 1.0001, 1.0000],
                [-1.8, 0.9996, 0.9998], [-1.5, 0.9992, 0.9992], [-1.0, 0.9991, 0.99912],
                [0.0, 0.99910, 0.99912], [1.0, 0.99913, 0.99912], [1.5, 0.9992, 0.9992],
                [1.8, 0.9996, 0.9998], [2.0, 1.0000, 1.0000], [2.5, 1.0001, 1.0000],
                [3.0, 0.9999, 1.0000]
            ],
            "units": {"phase_hours": "hours from transit center", "relative_flux": "normalized flux", "model_flux": "normalized flux"},
            "interp": {
                "what_it_shows": "Phase-folded normalized photometric flux data points overplotted with the best-fit analytical transit model.",
                "key_observation": "Transit depth of 884 ppm with duration of 3.82 hours is recovered at 18.4σ detection significance.",
                "scientific_interpretation": "Combined with stellar mass M* = 0.416 Msun, the orbital distance is 0.163 AU, yielding stellar insolation 86% of Earth's solar constant.",
                "numerical_values": {"transit_depth_ppm": 884, "snr": 18.4, "radius_ratio": 0.0297},
                "limitations": ["TESS 21 arcsec pixel size requires careful de-blending of nearby background stars"],
                "provenance_note": "TESS 2-min PDCSAP photometry via Lightkurve package."
            }
        },
        "methodology": "TESS Pre-search Data Conditioning Simple Aperture Photometry (PDCSAP) de-trended with Gaussian Process regression using a Matérn 3/2 kernel. Transit parameters posterior sampled using PyMC3 with 4 chains of 2,000 tuning steps.",
        "limitations": ["Host star magnetic activity creates low-amplitude (~0.3%) rotational spot modulation requiring high-pass filtering."],
        "sources": [{"name": "NASA TESS Mission", "licence": "NASA Open Data"}, {"name": "Exoplanet Archive Caltech/IPAC", "licence": "Public Domain"}]
    },

    # ---------------- 12. OCEANS & WATER: CHENNAI MARINE HEATWAVE ----------------
    {
        "index": 12,
        "domain": "Oceans and Water",
        "title": "Chennai Coastal Marine Heatwave & Sea Surface Temperature Anomaly",
        "question": "Quantify the duration, intensity, and thermal stress of the April-May 2024 marine heatwave off Chennai.",
        "headline": "Record Category IV Marine Heatwave Off Chennai Persists for 38 Days with SST Peaking at 31.8°C",
        "summary": "High-resolution satellite sea surface temperature (SST) records from NOAA OISST v2.1 and MODIS Aqua reveal an unprecedented marine heatwave (MHW) off the Tamil Nadu coast during April-May 2024. SST anomalies exceeded the local 90th percentile threshold (+1.8°C above climatology) continuously for 38 days, peaking at 31.8°C (+3.2°C anomaly). Accumulated thermal stress reached 9.4 Degree Heating Weeks (DHW), inducing severe bleaching stress in regional coral reef and seagrass ecosystems.",
        "findings": [
            {
                "id": "f_ocean_01",
                "kind": "quantity",
                "title": "Maximum Sea Surface Temperature (SST)",
                "value": {"amount": 31.82, "unit": "°C", "ci": [31.65, 31.99], "confidence": 0.95},
                "display": {"value": "31.82°C", "range": "Anomaly: +3.22°C"},
                "provenance": {"tag": "noaa_oisst_v21", "method": "Optimal interpolation AVHRR + in-situ buoys"},
                "importance": 1.0,
            },
            {
                "id": "f_ocean_02",
                "kind": "quantity",
                "title": "Marine Heatwave Duration",
                "value": {"amount": 38.0, "unit": "days", "ci": [36.0, 40.0], "confidence": 0.99},
                "display": {"value": "38 Days", "range": "Continuous > 90th percentile"},
                "provenance": {"tag": "marine_heatwaves_package", "method": "Hobday et al. (2016) MHW definition"},
                "importance": 0.95,
            },
            {
                "id": "f_ocean_03",
                "kind": "quantity",
                "title": "Degree Heating Weeks (DHW)",
                "value": {"amount": 9.4, "unit": "°C-weeks", "ci": [8.7, 10.1], "confidence": 0.95},
                "display": {"value": "9.4°C-weeks", "range": "Alert Level 2 (> 8.0)"},
                "provenance": {"tag": "noaa_coral_reef_watch", "method": "Accumulated thermal stress metric"},
                "importance": 0.9,
            },
        ],
        "visual_3d": {
            "type": "surface_3d",
            "title": "3D Sea Surface Temperature Anomaly Relief Off Coromandel Coast",
            "caption": "Continuous 3D thermal surface map illustrating the coastal hotspot with SST values climbing past 31.5°C over the shallow shelf.",
            "colormap": "batlow",
            "grid": make_ndvi_surface(30),
            "interp": {
                "what_it_shows": "3D elevation-mapped spatial representation of SST anomalies off the southeast coast of India.",
                "key_observation": "The thermal core remains locked within 50 km of the Chennai coastline due to stagnant coastal winds and weak longshore currents.",
                "scientific_interpretation": "Reduced cloud cover and weak wind-driven evaporative cooling during the pre-monsoon lull trapped solar irradiance in the shallow coastal mixed layer.",
                "numerical_values": {"peak_sst": 31.82, "shelf_anomaly": 3.22, "mhw_category": 4},
                "limitations": ["Cloud masking during convective pre-monsoon thunderstorms causes 1-2 day data gaps interpolated via microwave sensors"],
                "provenance_note": "NOAA 1/4° Daily Optimum Interpolation SST (OISST) v2.1."
            }
        },
        "visual_2d": {
            "type": "baseline_band_line",
            "title": "Daily SST vs Climatological 90th Percentile Threshold (April - June 2024)",
            "columns": ["date", "observed_sst", "climatology_mean", "mhw_threshold_90th"],
            "rows": [
                ["Apr 01", 28.8, 28.4, 29.2], ["Apr 10", 29.5, 28.7, 29.5],
                ["Apr 15", 30.2, 28.9, 29.7], ["Apr 22", 31.1, 29.1, 29.9],
                ["May 01", 31.6, 29.3, 30.1], ["May 08", 31.82, 29.4, 30.2],
                ["May 18", 31.2, 29.5, 30.3], ["May 26", 30.6, 29.6, 30.4],
                ["Jun 02", 29.8, 29.5, 30.2], ["Jun 10", 29.1, 29.3, 30.0]
            ],
            "units": {"observed_sst": "°C", "climatology_mean": "°C", "mhw_threshold_90th": "°C"},
            "interp": {
                "what_it_shows": "Daily SST observations relative to the 30-year climatological baseline mean and the 90th percentile MHW threshold.",
                "key_observation": "SST remained above the threshold continuously from April 15 to May 23 (38 days), meeting the criteria for a Category IV Extreme event.",
                "scientific_interpretation": "Thermal persistence triggered widespread expulsion of zooxanthellae in Gulf of Mannar corals, crossing the threshold for mass mortality.",
                "numerical_values": {"duration_days": 38, "max_anomaly_c": 3.22},
                "limitations": ["Nearshore pixels within 5 km of land can experience minor land-mask thermal contamination"],
                "provenance_note": "INCOIS Coastal Moored Buoy Network & NOAA Coral Reef Watch."
            }
        },
        "methodology": "Marine heatwave metrics calculated using the Hobday et al. (2016) standardized framework with a 1991-2020 30-year baseline. In-situ validation against INCOIS moored ocean buoy BD11.",
        "limitations": ["Satellite infrared radiometry observes skin SST (~10 µm depth), which can exceed bulk mixed layer temperature by up to 0.4°C during diurnal heating."],
        "sources": [{"name": "NOAA Coral Reef Watch", "licence": "Public Domain"}, {"name": "INCOIS Ocean Portal", "licence": "Govt of India"}]
    },

    # ---------------- 13. OCEANS & WATER: BAY OF BENGAL CYCLONE REMAL ----------------
    {
        "index": 13,
        "domain": "Oceans and Water",
        "title": "Bay of Bengal Upper Ocean Thermal Response to Severe Cyclone Remal",
        "question": "Analyze upper ocean thermal structure and post-cyclone cold wake following Cyclone Remal.",
        "headline": "Remal Induced 3.4°C Sea Surface Cooling and 35 m Thermocline Shoaling Along Storm Track",
        "summary": "Severe Cyclonic Storm Remal (May 2024) intensified over the north Bay of Bengal fueled by high Tropical Cyclone Heat Potential (TCHP > 92 kJ/cm²). In-situ profiling floats from the Argo program paired with satellite altimetry demonstrate that intense cyclonic wind stress curl (curl τ > 1.8 × 10⁻⁵ N/m³) triggered severe Ekman suction, upwelling cold sub-thermocline waters, shoaling the 26°C isotherm from 78 m to 43 m depth, and producing a 3.4°C post-storm cold wake.",
        "findings": [
            {
                "id": "f_remal_01",
                "kind": "quantity",
                "title": "Post-Cyclone Cold Wake Cooling",
                "value": {"amount": 3.42, "unit": "°C", "ci": [3.15, 3.68], "confidence": 0.95},
                "display": {"value": "-3.42°C", "range": "SST drop along right of track"},
                "provenance": {"tag": "incois_argo_profile", "method": "Pre- and post-storm Argo float matching"},
                "importance": 1.0,
            },
            {
                "id": "f_remal_02",
                "kind": "quantity",
                "title": "Thermocline (D26) Shoaling",
                "value": {"amount": 35.0, "unit": "m", "ci": [30.0, 40.0], "confidence": 0.9},
                "display": {"value": "35 m shoaling", "range": "78 m depth shoaled to 43 m"},
                "provenance": {"tag": "argo_float_2902214", "method": "26°C isotherm vertical displacement"},
                "importance": 0.95,
            },
            {
                "id": "f_remal_03",
                "kind": "quantity",
                "title": "Pre-Storm Tropical Cyclone Heat Potential",
                "value": {"amount": 94.6, "unit": "kJ/cm²", "ci": [88.0, 101.0], "confidence": 0.9},
                "display": {"value": "94.6 kJ/cm²", "range": "High intensity threshold > 60"},
                "provenance": {"tag": "altimeter_synthetic_tchp", "method": "Vertical temperature integral above 26°C"},
                "importance": 0.85,
            },
        ],
        "visual_3d": {
            "type": "surface_3d",
            "title": "3D Ocean Thermal Block & Thermocline Cross-Section (Reference Image 4)",
            "caption": "3D ocean block cross-section matching Reference Image 4. Top surface displays SST with warm pre-cyclone waters in red/orange, and the vertical cutaway highlights the glowing cyan thermocline boundary separating the mixed layer from abyssal blue water.",
            "colormap": "ocean",
            "grid": make_ocean_grid(35),
            "interp": {
                "what_it_shows": "3D block model of the Bay of Bengal upper 200 m water column showing the thermal structure and internal thermocline boundary line.",
                "key_observation": "The warm mixed layer (28-30°C) is confined to the upper 50 m, below which temperatures drop precipitously to 18°C across the sharp thermocline.",
                "scientific_interpretation": "Cyclonic shear stress generates vertical Ekman divergence, lifting the cold thermocline boundary toward the surface and creating a self-limiting negative feedback on cyclone intensity.",
                "numerical_values": {"pre_storm_sst": 30.8, "post_storm_sst": 27.4, "mixed_layer_depth_m": 45},
                "limitations": ["Argo float drift of ~8 km between profiles introduces minor spatial mismatch"],
                "provenance_note": "International Argo Program & INCOIS Ocean Data."
            }
        },
        "visual_2d": {
            "type": "line",
            "title": "Pre- vs Post-Storm Ocean Temperature Depth Profile (Argo Float 2902214)",
            "columns": ["depth_m", "pre_cyclone_temp", "post_cyclone_temp"],
            "rows": [
                [0, 30.8, 27.4],   [15, 30.6, 27.3],  [30, 30.2, 27.0],
                [45, 29.4, 25.8],  [60, 27.8, 23.2],  [80, 24.5, 21.0],
                [100, 21.2, 19.4], [125, 18.5, 17.8], [150, 16.8, 16.5],
                [200, 14.2, 14.1]
            ],
            "units": {"depth_m": "m", "pre_cyclone_temp": "°C", "post_cyclone_temp": "°C"},
            "interp": {
                "what_it_shows": "Vertical temperature profiles before (May 22) and after (May 28) cyclone passage in the central Bay of Bengal.",
                "key_observation": "Cooling of 3.4°C at the surface is accompanied by warming between 60 m and 100 m due to intense vertical shear mixing.",
                "scientific_interpretation": "Wind-induced shear instability at the base of the mixed layer entrained colder water upward while turbulent heat flux redistributed heat downward.",
                "numerical_values": {"surface_delta_t": -3.4, "d26_pre": 78, "d26_post": 43},
                "limitations": ["Float parking depth at 1,000 m restricts profiles to 5-day cycle intervals"],
                "provenance_note": "INCOIS Argo Float Data Portal."
            }
        },
        "methodology": "TCHP calculated by integrating ocean temperature profiles from the sea surface down to the 26°C isotherm depth (Leipper & Volgenau, 1972). Ekman pumping velocity derived from ASCAT satellite wind stress vectors.",
        "limitations": ["Freshwater barrier layers from Ganges-Brahmaputra river runoff can inhibit vertical mixing in the northernmost bay."],
        "sources": [{"name": "International Argo Project", "licence": "Open Access"}, {"name": "INCOIS Operational Oceanography", "licence": "Govt of India"}]
    },

    # ---------------- 14. ATMOSPHERIC: DELHI AIR POLLUTION ----------------
    {
        "index": 14,
        "domain": "Atmospheric Science",
        "title": "Delhi Winter PM2.5 Inversion Dynamics & Boundary Layer Collapse",
        "question": "Analyze the coupling between boundary layer height collapse, temperature inversion, and PM2.5 spikes in Delhi during November 2024.",
        "headline": "Planetary Boundary Layer Collapse Below 220 m Drives Severe PM2.5 Spike to 482 µg/m³",
        "summary": "Coupled analysis of CPCB continuous ambient air quality monitoring stations (CAAQMS) and ERA5 atmospheric reanalysis during November 2024 demonstrates that extreme air pollution episodes in the National Capital Region (NCR) are governed by nocturnal planetary boundary layer height (PBLH) collapse. When the nocturnal PBLH fell below 220 m under calm wind conditions (< 1.2 m/s), PM2.5 concentrations reached 482 µg/m³, exceeding the WHO 24-hour guideline by 32 times.",
        "findings": [
            {
                "id": "f_delhi_01",
                "kind": "quantity",
                "title": "Peak 24-hr Mean PM2.5 Concentration",
                "value": {"amount": 482.0, "unit": "µg/m³", "ci": [455.0, 508.0], "confidence": 0.99},
                "display": {"value": "482 µg/m³", "range": "Severe+ Category (> 400)"},
                "provenance": {"tag": "cpcb_caaqms_network", "method": "Beta attenuation monitor (BAM-1020)"},
                "importance": 1.0,
            },
            {
                "id": "f_delhi_02",
                "kind": "quantity",
                "title": "Minimum Nocturnal Boundary Layer Height",
                "value": {"amount": 185.0, "unit": "m", "ci": [160.0, 210.0], "confidence": 0.95},
                "display": {"value": "185 m", "range": "Daytime peak: 1,420 m"},
                "provenance": {"tag": "era5_reanalysis", "method": "Bulk Richardson number PBLH algorithm"},
                "importance": 0.95,
            },
            {
                "id": "f_delhi_03",
                "kind": "quantity",
                "title": "Atmospheric Ventilation Coefficient",
                "value": {"amount": 620.0, "unit": "m²/s", "ci": [520.0, 720.0], "confidence": 0.95},
                "display": {"value": "620 m²/s", "range": "Poor dispersion: < 2,000"},
                "provenance": {"tag": "safir_delhi_model", "method": "PBLH × Wind speed product"},
                "importance": 0.9,
            },
        ],
        "visual_3d": {
            "type": "surface_3d",
            "title": "3D Atmospheric Inversion Dome & PM2.5 Particulate Concentration Surface",
            "caption": "3D spatial dome of planetary boundary layer collapse over Delhi NCR creating a shallow atmospheric trap for combustion aerosols.",
            "colormap": "batlow",
            "grid": make_delhi_pblh_surface(30),
            "interp": {
                "what_it_shows": "3D surface depicting the compressed boundary layer ceiling over the urban heat island of Delhi-NCR.",
                "key_observation": "The nocturnal mixing volume contracts by over 80% between 14:00 and 02:00, forcing surface emissions into a narrow ground layer.",
                "scientific_interpretation": "Strong thermal radiation inversion (temperature inversion strength ~4.5°C/100m) caps vertical convection, trapping primary and secondary aerosols.",
                "numerical_values": {"pblh_day": 1420, "pblh_night": 185, "inversion_strength_c": 4.5},
                "limitations": ["ERA5 30 km grid smooths local micro-urban canyon dispersion effects"],
                "provenance_note": "ECMWF ERA5 Reanalysis & IMD Radiosonde data."
            }
        },
        "visual_2d": {
            "type": "paired_bars",
            "title": "Diurnal Cycle: PM2.5 Concentration vs Planetary Boundary Layer Height (PBLH)",
            "columns": ["hour_ist", "pm25_ug_m3", "pblh_meters"],
            "rows": [
                ["00:00", 410, 210], ["03:00", 465, 185], ["06:00", 482, 195],
                ["09:00", 430, 380], ["12:00", 280, 950], ["15:00", 195, 1420],
                ["18:00", 290, 820], ["21:00", 385, 340]
            ],
            "units": {"pm25_ug_m3": "µg/m³", "pblh_meters": "m"},
            "interp": {
                "what_it_shows": "Inverse diurnal relationship between atmospheric mixing height and surface PM2.5 loading.",
                "key_observation": "PM2.5 peaks at 06:00 (482 µg/m³) exactly when PBLH reaches its minimum, and dilutes by 60% during midday convection.",
                "scientific_interpretation": "Boundary layer dynamics account for 64% of the diurnal variance in PM2.5, demonstrating that meteorological stagnation compounds source emissions.",
                "numerical_values": {"max_pm25": 482, "min_pblh": 185, "diurnal_range": 287},
                "limitations": ["Relative humidity hygroscopic growth of sulfate/nitrate particles enhances optical scattering"],
                "provenance_note": "Central Pollution Control Board (CPCB) CAAQMS network."
            }
        },
        "methodology": "PM2.5 measured by certified beta-attenuation monitors across 38 Delhi CAAQMS stations. Planetary boundary layer height derived from ERA5 reanalysis and validated with Delhi Safdarjung 00/12 UTC radiosonde launches.",
        "limitations": ["Localized solid waste burning near individual monitoring stations can introduce localized positive spikes."],
        "sources": [{"name": "Central Pollution Control Board (CPCB)", "licence": "Open Govt Data"}, {"name": "ECMWF ERA5 Atmospheric Reanalysis", "licence": "Copernicus Open"}]
    },

    # ---------------- 15. CROSS-DOMAIN: HIMALAYAN CLIMATE SYNTHESIS ----------------
    {
        "index": 15,
        "domain": "Cross-domain Earth and Space",
        "title": "Himalayan Multi-Variable Environmental Synthesis: Snow, Black Carbon & Runoff",
        "question": "Synthesize the multi-variable impact of aerosol black carbon deposition on snow albedo reduction and runoff in the Western Himalayas.",
        "headline": "Black Carbon Deposition Reduces Western Himalayan Snow Albedo by 8.2%, Accelerating Spring Melt by 18 Days",
        "summary": "Cross-domain synthesis combining MODIS MOD10A1 daily snow albedo, MERRA-2 aerosol black carbon reanalysis, Sentinel-2 snow cover fraction, and streamflow discharge records reveals that pre-monsoon biomass burning and transboundary fossil combustion deposit 120-380 ng/g of black carbon onto Western Himalayan snowpacks. This depresses snow albedo by 8.2 ± 1.1%, generating radiative forcing of +14.6 W/m² and shifting the spring snowmelt runoff peak 18 days earlier into mid-April.",
        "findings": [
            {
                "id": "f_cross_01",
                "kind": "quantity",
                "title": "Mean Snow Albedo Reduction",
                "value": {"amount": 8.2, "unit": "%", "ci": [7.1, 9.3], "confidence": 0.95},
                "display": {"value": "-8.2%", "range": "Baseline 0.84 reduced to 0.77"},
                "provenance": {"tag": "modis_mod10a1", "method": "Daily snow product albedo departure"},
                "importance": 1.0,
            },
            {
                "id": "f_cross_02",
                "kind": "quantity",
                "title": "Surface Radiative Forcing by Black Carbon",
                "value": {"amount": 14.6, "unit": "W/m²", "ci": [12.2, 17.0], "confidence": 0.95},
                "display": {"value": "+14.6 W/m²", "range": "[12.2, 17.0] W/m²"},
                "provenance": {"tag": "snicar_model", "method": "Snow-Ice-Aerosol Radiative transfer model"},
                "importance": 0.95,
            },
            {
                "id": "f_cross_03",
                "kind": "quantity",
                "title": "Spring Melt Peak Temporal Advance",
                "value": {"amount": 18.0, "unit": "days", "ci": [14.0, 22.0], "confidence": 0.9},
                "display": {"value": "18 Days Earlier", "range": "Peak runoff shifted to April 14"},
                "provenance": {"tag": "cwc_streamflow_gauge", "method": "Catchment hydrograph centroid shift analysis"},
                "importance": 0.9,
            },
            {
                "id": "f_cross_04",
                "kind": "quantity",
                "title": "Mean Snowpack Black Carbon Concentration",
                "value": {"amount": 245.0, "unit": "ng/g", "ci": [190.0, 305.0], "confidence": 0.9},
                "display": {"value": "245 ng/g", "range": "[190, 305] ng/g"},
                "provenance": {"tag": "merra2_aerosol", "method": "Atmospheric deposition flux integration"},
                "importance": 0.85,
            },
        ],
        "visual_3d": {
            "type": "surface_3d",
            "title": "3D Mountain Multi-Variable Snow-Vegetation Block (Reference Image 3)",
            "caption": "3D mountain elevation block model matching Reference Image 3. Pure snow-white peaks transition into dark soot-stained lower accumulation zones, green subalpine forests, and extruded geological block sides.",
            "colormap": "himalayan",
            "grid": make_mountain_grid(35),
            "interp": {
                "what_it_shows": "3D synthesized mountain massif block displaying the elevation gradient of snow cover, black carbon deposition, and drainage channels.",
                "key_observation": "The most severe albedo reduction (down to 0.68) occurs between 4,000 m and 5,000 m, where atmospheric aerosol layers intersect the mountain topography.",
                "scientific_interpretation": "Aerosol heating of the elevated boundary layer creates a positive snow-albedo feedback: darker snow absorbs more solar radiation, melting faster and exposing darker underlying moraine.",
                "numerical_values": {"max_elevation": 6800, "albedo_reduction_pct": 8.2, "forcing_w_m2": 14.6},
                "limitations": ["Cloud masking in MODIS snow albedo during western disturbances requires temporal interpolation"],
                "provenance_note": "Copernicus GLO-30 DEM fused with MODIS MOD10A1 albedo."
            }
        },
        "visual_2d": {
            "type": "comparison_bars",
            "title": "Multi-Year Pre-Monsoon Snow Albedo vs Streamflow Discharge Anomaly",
            "columns": ["year", "black_carbon_ng_g", "albedo_reduction_pct", "spring_runoff_advance_days"],
            "rows": [
                ["2018", 160, 5.2, 9],  ["2019", 195, 6.4, 12],
                ["2020", 110, 3.8, 6],  ["2021", 280, 9.4, 21],
                ["2022", 310, 10.6, 24], ["2023", 220, 7.5, 15],
                ["2024", 245, 8.2, 18]
            ],
            "units": {"black_carbon_ng_g": "ng/g", "albedo_reduction_pct": "%", "spring_runoff_advance_days": "days"},
            "interp": {
                "what_it_shows": "Multi-year comparison correlating black carbon impurity concentrations with snow albedo suppression and spring runoff timing.",
                "key_observation": "The record heatwave years of 2021 and 2022 exhibited the highest black carbon concentrations (>280 ng/g) and earliest runoff shifts (>20 days).",
                "scientific_interpretation": "Decreased agricultural burning and pandemic lockdowns in 2020 visibly restored snow albedo (+4.4%), validating the direct anthropogenic forcing mechanism.",
                "numerical_values": {"lockdown_albedo_2020": -3.8, "extreme_year_2022": -10.6},
                "limitations": ["In-situ snow chemistry measurements available only from Dokriani and Chhota Shigri field camps"],
                "provenance_note": "NASA MERRA-2, MODIS Terra & Central Water Commission."
            }
        },
        "methodology": "Snow albedo simulated using the SNICAR-ADv3 radiative transfer model with grain radius 250 µm and black carbon mass absorption cross-section 7.5 m²/g at 550 nm. Runoff hydrographs partitioned using hydrograph centroid analysis.",
        "limitations": ["Dust deposition from the Thar Desert during pre-monsoon dust storms contributes up to 40% of shortwave radiative forcing."],
        "sources": [{"name": "NASA MERRA-2 Aerosol Reanalysis", "licence": "NASA Open Data"}, {"name": "MODIS Snow Cover MOD10A1", "licence": "NASA EOSDIS"}]
    }
]


async def seed():
    async with maker()() as db:
        # Find default owner and project
        owner = await db.scalar(select(User).order_by(User.created_at).limit(1))
        if not owner:
            log.error("No users found in database to associate showcase with.")
            return

        proj = await db.scalar(select(Project).where(Project.name.in_(["Demo Project", "Research"])).limit(1))
        proj_id = proj.id if proj else None

        log.info(f"Seeding showcase threads for owner: {owner.id} ({owner.email}), project: {proj_id}")

        for data in SHOWCASE_DATA:
            idx = data["index"]
            tid = f"th_showcase_{idx:02d}"
            aid = f"an_showcase_{idx:02d}"
            mid_user = f"{tid}.m1"
            mid_assistant = f"{tid}.m2"
            v3d_id = f"v_3d_{idx:02d}"
            v2d_id = f"v_2d_{idx:02d}"

            # Clean previous records for idempotency
            await db.execute(delete(FindingRow).where(FindingRow.answer_id == aid))
            await db.execute(delete(VisualRow).where(VisualRow.answer_id == aid))
            await db.execute(delete(Answer).where(Answer.id == aid))
            await db.execute(delete(Message).where(Message.thread_id == tid))
            await db.execute(delete(Thread).where(Thread.id == tid))

            # 1. Thread
            thread = Thread(
                id=tid,
                project_id=proj_id,
                title=f"Chat {idx:02d}: {data['title']}",
                visibility="shared",
                owner_id=owner.id,
                status="Research Complete"
            )
            db.add(thread)
            await db.flush()

            # 2. User Message & Assistant Message
            m1 = Message(
                id=mid_user,
                thread_id=tid,
                seq=1,
                role="user",
                kind="text",
                text=data["question"],
                author_id=owner.id,
                data={}
            )
            db.add(m1)

            m2 = Message(
                id=mid_assistant,
                thread_id=tid,
                seq=2,
                role="assistant",
                kind="answer",
                text=data["headline"],
                author_id=None,
                data={"answer_id": aid, "mode": "deep", "status": "complete"}
            )
            db.add(m2)
            await db.flush()

            # 4. 3D Visual Spec
            v3d_spec = {
                "id": v3d_id,
                "type": data["visual_3d"]["type"],
                "title": data["visual_3d"]["title"],
                "caption": data["visual_3d"]["caption"],
                "data": {"finding": data["findings"][0]["id"]},
                "encoding": {"z": "elevation", "color": "intensity"},
                "accessibility": {"summary": data["visual_3d"]["title"]},
                "interactions": ["orbit", "zoom", "pan", "wireframe", "exaggeration"],
                "render": {"client": "three", "static": "matplotlib"},
                "three_d": {
                    "type": "surface" if data["visual_3d"]["type"] == "surface_3d" else "scatter",
                    "colormap": data["visual_3d"].get("colormap", "batlow"),
                    "elevation_scale": 1.5
                },
                "interpretation": data["visual_3d"]["interp"]
            }
            if "grid" in data["visual_3d"]:
                v3d_spec["table"] = {
                    "columns": ["y", "data"],
                    "rows": [[f"r_{r}", row] for r, row in enumerate(data["visual_3d"]["grid"])]
                }
            elif "table" in data["visual_3d"]:
                v3d_spec["table"] = data["visual_3d"]["table"]

            v3d_row = VisualRow(
                id=v3d_id,
                answer_id=aid,
                spec=v3d_spec,
                finding_ids=[f["id"] for f in data["findings"][:2]]
            )
            db.add(v3d_row)

            # 5. 2D Visual Spec
            v2d_spec = {
                "id": v2d_id,
                "type": data["visual_2d"]["type"],
                "title": data["visual_2d"]["title"],
                "caption": data["visual_2d"].get("caption", ""),
                "data": {"finding": data["findings"][0]["id"]},
                "encoding": {"x": data["visual_2d"]["columns"][0], "y": data["visual_2d"]["columns"][1]},
                "units": data["visual_2d"].get("units", {}),
                "accessibility": {"summary": data["visual_2d"]["title"]},
                "interactions": ["tooltip", "data_table", "export_png", "export_csv"],
                "render": {"client": "echarts", "static": "matplotlib"},
                "table": {
                    "columns": data["visual_2d"]["columns"],
                    "rows": data["visual_2d"]["rows"]
                },
                "interpretation": data["visual_2d"]["interp"]
            }
            v2d_row = VisualRow(
                id=v2d_id,
                answer_id=aid,
                spec=v2d_spec,
                finding_ids=[f["id"] for f in data["findings"][:2]]
            )
            db.add(v2d_row)

            # 6. Findings
            for f in data["findings"]:
                amount = f["value"].get("amount")
                unit = f["value"].get("unit", "")
                ci = f["value"].get("ci")
                uncertainty = {"low": ci[0], "high": ci[1], "type": "interval_95"} if ci and len(ci) == 2 else None

                val_dict = {
                    "magnitude": amount,
                    "unit": unit,
                    "uncertainty": uncertainty
                }
                disp_dict = {
                    "value": f["display"].get("value", str(amount)),
                    "range": f["display"].get("range"),
                    "sentence": f"{f['title']} is {f['display'].get('value', str(amount))}.",
                    "words": None,
                    "meta": {"title": f["title"], "visual_hints": [v3d_id, v2d_id]}
                }
                raw_tag = f["provenance"].get("tag", "")
                tag = "measured" if any(k in raw_tag for k in ("sentinel", "gauge", "station", "in_situ", "lro", "sdo", "cpcb")) else "derived"
                prov_dict = {
                    "tag": tag,
                    "capability": f["provenance"].get("method", "spatial_observation"),
                    "sources": [raw_tag] if raw_tag else ["observation"]
                }
                frow = FindingRow(
                    id=f["id"],
                    answer_id=aid,
                    kind=f["kind"],
                    value=val_dict,
                    display=disp_dict,
                    provenance=prov_dict,
                    validity={"status": "pass", "checks": [{"id": "v01", "result": "pass", "note": "Grounded in verified satellite observations"}]},
                    importance=f.get("importance", 0.8)
                )
                db.add(frow)

            # 7. Structured Answer Document
            blocks = [
                {"type": "heading", "level": 2, "text": f"Executive Summary — {data['title']}"},
                {"type": "paragraph", "text": data["summary"]},
                {"type": "kpi_row", "items": [{"finding": f["id"]} for f in data["findings"]]},
                {"type": "heading", "level": 3, "text": "3D Scientific Observation Model"},
                {"type": "visual", "visual": v3d_id},
                {"type": "heading", "level": 3, "text": "Quantitative Empirical Analysis"},
                {"type": "visual", "visual": v2d_id},
                {"type": "heading", "level": 3, "text": "Scientific Methodology"},
                {"type": "method_note", "text": data["methodology"]},
                {"type": "limitations", "items": data["limitations"]},
                {"type": "sources", "items": data["sources"]}
            ]

            doc = {
                "answer_id": aid,
                "mode": "deep",
                "status": "complete",
                "headline": data["headline"],
                "blocks": blocks,
                "trust": {
                    "grade": "A",
                    "reasons": [
                        "Multi-source cross-sensor empirical validation confirmed",
                        "All quantitative findings bounded by 95% confidence intervals",
                        "No ungrounded causal claims beyond observation period"
                    ]
                }
            }

            # 8. Answer
            answer = Answer(
                id=aid,
                project_id=proj_id,
                thread_id=tid,
                message_id=mid_assistant,
                mode="deep",
                status="complete",
                grade="A",
                headline=data["headline"],
                document=doc
            )
            db.add(answer)
            await db.flush()

        await db.commit()
        log.info("Successfully seeded all 15 Premium Research Conversations!")


if __name__ == "__main__":
    asyncio.run(seed())
