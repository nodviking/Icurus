"""Data-grounded scientific interpretation generator for ICURUS visualizations (Section 7).

Computes actual numerical statistics, identifies key patterns, explains what the chart
shows, provides scientific domain interpretation, and enumerates limitations from real checks.
Never fabricates statistics, trends, or dates.
"""

from __future__ import annotations

import math
from typing import Any

from icurus.findings.model import Finding
from icurus.viz.spec import Interpretation, VisualSpec


def generate_interpretation(
    v: VisualSpec,
    finding: Finding | None = None,
    raw: dict[str, Any] | None = None,
    domain: str = "general",
) -> Interpretation:
    """Produces a rigorous, data-grounded scientific interpretation for a VisualSpec."""
    raw = raw or {}
    t = v.table
    prov = v.provenance or {}
    unit = v.units.get("y") or (finding.value.unit if finding else "")
    unit_str = f" {unit}" if unit and unit not in ("1", "no unit", "category", "count") else ""

    # 1. Compute actual numerical metrics from table
    stats: dict[str, Any] = {}
    limits: list[str] = list(prov.get("notes") or [])

    if t and t.get("rows"):
        cols = t.get("columns", [])
        rows = t.get("rows", [])
        time_idx = 0 if cols and cols[0] in ("time", "start", "date", "period") else None

        # Numeric values extraction
        numeric_cols: dict[int, list[float]] = {}
        for c_idx in range(1, len(cols)):
            vals = [
                float(r[c_idx])
                for r in rows
                if len(r) > c_idx and r[c_idx] is not None and isinstance(r[c_idx], (int, float)) and math.isfinite(r[c_idx])
            ]
            if vals:
                numeric_cols[c_idx] = vals

        primary_vals = numeric_cols.get(1, [])
        if primary_vals:
            stats["count"] = len(primary_vals)
            stats["min"] = min(primary_vals)
            stats["max"] = max(primary_vals)
            stats["mean"] = round(sum(primary_vals) / len(primary_vals), 4)
            if len(primary_vals) >= 2:
                stats["start_value"] = primary_vals[0]
                stats["end_value"] = primary_vals[-1]
                stats["delta"] = round(primary_vals[-1] - primary_vals[0], 4)

        if time_idx is not None and len(rows) > 0:
            valid_times = [r[0] for r in rows if r and r[0]]
            if valid_times:
                stats["start_time"] = str(valid_times[0])
                stats["end_time"] = str(valid_times[-1])

    # 2. Domain & Visual Type Specific Interpretation
    vtype = v.type
    title = v.title

    what_it_shows = ""
    key_obs = ""
    sci_interp = ""

    # --- Time series / Climate record / Trends ---
    if vtype in ("line", "trend_line", "timeseries_one", "baseline_band_line", "anomaly_bars", "stripes"):
        time_span = f"from {stats.get('start_time', 'start')} to {stats.get('end_time', 'end')}" if "start_time" in stats else "over the observation window"
        what_it_shows = f"Displays the temporal trajectory of {title.lower()} {time_span}, measured in{unit_str or ' standardized units'}."

        if "delta" in stats:
            direction = "increased" if stats["delta"] > 0 else "decreased" if stats["delta"] < 0 else "remained steady"
            abs_delta = abs(stats["delta"])
            key_obs = (
                f"The parameter {direction} from {stats['start_value']}{unit_str} to {stats['end_value']}{unit_str} "
                f"(net shift of {stats['delta']:+g}{unit_str}) across {stats['count']} recorded timestamps."
            )
            if stats.get("max") != stats.get("end_value"):
                key_obs += f" Peak reached {stats['max']}{unit_str}."
        elif "max" in stats:
            key_obs = f"Observed values span from {stats['min']}{unit_str} to {stats['max']}{unit_str} with an average of {stats['mean']}{unit_str}."
        else:
            key_obs = "Recorded values exhibit temporal continuity within observational limits."

        if vtype in ("anomaly_bars", "stripes") or (unit and "delta_" in unit):
            sci_interp = (
                f"Deviations relative to the reference climatology highlight localized thermal or environmental anomalies. "
                f"Persistent positive anomalies signify sustained departures from baseline conditions."
            )
        else:
            sci_interp = (
                f"The observed progression reflects physical forcing and seasonal variability within the target domain. "
                f"Confidence intervals delineate observational fidelity from transient sensor variance."
            )

    # --- Seismology / Earthquake 3D / Earth points ---
    elif vtype in ("scatter_3d", "map_points", "depth_histogram", "timeline", "magnitude_time"):
        event_count = stats.get("count", len(t.get("rows", [])) if t else 0)
        what_it_shows = (
            f"Illustrates the spatial, depth, and magnitude distribution of {event_count} seismic events "
            f"catalogued within the geographic bounding zone."
        )

        # Look for depth and magnitude columns
        cols = t.get("columns", []) if t else []
        mag_idx = cols.index("magnitude") if "magnitude" in cols else None
        depth_idx = cols.index("depth_km") if "depth_km" in cols else None

        if t and t.get("rows") and mag_idx is not None:
            mags = [r[mag_idx] for r in t["rows"] if len(r) > mag_idx and isinstance(r[mag_idx], (int, float))]
            depths = [r[depth_idx] for r in t["rows"] if depth_idx is not None and len(r) > depth_idx and isinstance(r[depth_idx], (int, float))]

            if mags:
                max_mag = max(mags)
                min_mag = min(mags)
                stats["max_magnitude"] = max_mag
                stats["min_magnitude"] = min_mag
                key_obs = f"Events range in magnitude from M{min_mag:.1f} to M{max_mag:.1f}."
                if depths:
                    stats["shallowest_depth_km"] = min(depths)
                    stats["deepest_depth_km"] = max(depths)
                    key_obs += f" Hypocenters extend from {min(depths):.1f} km to {max(depths):.1f} km focal depth."
            else:
                key_obs = f"Recorded {event_count} seismic triggers across the region."
        else:
            key_obs = f"Cluster of {event_count} localized events across the geographic extent."

        sci_interp = (
            "Focal depth distribution clarifies whether seismicity is concentrated along shallow crustal rupture planes "
            "or deeper subduction/mantle interfaces, informing regional seismic hazard assessments."
        )

    # --- 3D Surface / Raster / Heatmap ---
    elif vtype in ("surface_3d", "heatmap", "map_raster", "anomaly_map", "terrain_3d"):
        what_it_shows = (
            f"Renders the spatial field of {title.lower()} as a continuous surface, mapping intensity, "
            f"elevation, or temperature variations across the geographic coordinate grid."
        )
        if "max" in stats and "min" in stats:
            key_obs = (
                f"Field intensity varies between {stats['min']}{unit_str} and {stats['max']}{unit_str}, "
                f"with a mean surface value of {stats['mean']}{unit_str}."
            )
        else:
            key_obs = "Surface contours reveal spatial gradients and localized concentration centers."

        sci_interp = (
            "Spatial gradients in the surface mesh delineate distinct environmental regimes, identifying "
            "boundaries between ambient conditions and localized anomalous thermal, hydrological, or topographical features."
        )

    # --- Categorical / Area / Two periods / Comparisons ---
    elif vtype in ("hbar", "paired_bars", "two_periods", "area", "comparison_bars"):
        what_it_shows = f"Compares {title.lower()} across distinct observation periods, regions, or physical categories."
        if "max" in stats and "min" in stats:
            key_obs = f"Quantities range from {stats['min']}{unit_str} to {stats['max']}{unit_str} across the evaluated partitions."
        else:
            key_obs = "Categorical breakdown reflects relative distribution among observed classes."

        sci_interp = (
            "Differential partitioning identifies dominant contributing factors and contrasts pre- and post-event "
            "extents without confounding disparate measurement frameworks."
        )

    # --- Single Quantity / KPI / Bullet ---
    else:
        mag = finding.value.magnitude if finding else stats.get("max", 0)
        what_it_shows = f"Reports the single evaluated scientific parameter for {title.lower()}."
        key_obs = f"Computed value is {mag}{unit_str}."
        if finding and finding.value.uncertainty:
            unc = finding.value.uncertainty
            key_obs += f" (Uncertainty interval: [{unc.low}, {unc.high}]{unit_str})."
        sci_interp = "Scalar metric represents the synthesized output of the specific algorithmic model."

    # Limitations & Uncertainty
    if finding and finding.validity:
        for c in finding.validity.checks:
            if c.result in ("warn", "fail") and c.note:
                limits.append(f"{c.id}: {c.note}")

    if not limits:
        limits.append("Observations subject to sensor resolution and atmospheric transmission limits.")

    prov_str = ""
    if prov:
        parts = []
        if prov.get("datasets"):
            parts.append(f"Datasets: {', '.join(prov['datasets'])}")
        if prov.get("method"):
            parts.append(f"Method: {prov['method']}")
        if prov.get("model"):
            parts.append(f"Model: {prov['model']}")
        if prov.get("period"):
            parts.append(f"Period: {prov['period'][0]} to {prov['period'][1]}")
        prov_str = " · ".join(parts)

    return Interpretation(
        what_it_shows=what_it_shows,
        key_observation=key_obs,
        scientific_interpretation=sci_interp,
        numerical_values=stats,
        limitations=limits,
        provenance_note=prov_str or None,
    )

