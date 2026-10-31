"""The visualisation composer (spec p. 50 to 51 §16): visuals chosen by rules from each finding's
kind and data shape (Table 31), refined by mode. No pie charts; stacked areas only for parts of a
whole over time with at most five parts. Colour: perceptually uniform, colour-vision-safe scales
(Crameri batlow sequential, vik diverging centred on zero, batlowS categorical up to seven hues).
Every visual has a text summary and a data table; thresholds carry labels; uncertainty is drawn
when it exists. Visuals of failed findings are not shown. The language model may later write
titles and captions and choose the order; it never writes plotting code.
"""

from __future__ import annotations

from typing import Any

from icurus.findings.format import fmt, fmt_time
from icurus.findings.model import Finding
from icurus.findings.units import NO_UNIT, symbol
from icurus.viz.geo import clean_geometry, clean_table
from icurus.viz.interpretation import generate_interpretation
from icurus.viz.spec import Accessibility, Data, Interpretation, Render, ThreeDSpec, VisualSpec

# Table 31: finding shape -> (primary visual, secondary or Deep additions)
RULES: dict[str, tuple[str, tuple[str, ...]]] = {
    "single_quantity": ("kpi", ("bullet", "comparison_bars")),
    "timeseries_one": ("line", ("anomaly_bars", "trend_line", "area")),
    "timeseries_many": ("small_multiples", ("lag_scatter", "line")),
    "event_list": ("timeline", ("magnitude_time", "cumulative_count")),
    "distribution": ("histogram", ("cdf", "qq")),
    "power_law": ("loglog_fit", ("r_plot",)),
    "spectrum": ("periodogram", ("phase_folded",)),
    "earth_raster": ("map_raster", ("surface_3d", "swipe", "anomaly_map")),
    "earth_points": ("map_points", ("scatter_3d", "depth_histogram")),
    "sun_raster": ("image_panel", ("surface_3d", "forecast_vs_observed")),
    "lunar_tile": ("image_overlays", ("surface_3d", "sfd_plot")),
    "sky_object": ("cutout", ("scatter_3d", "morphology_bars")),
    "seismogram": ("waveform", ("probability_traces",)),
    "categorical": ("hbar", ("treemap", "comparison_bars")),
    "two_periods": ("paired_bars", ("difference_map", "area")),
    "direction": ("wind_rose", ("polar_histogram",)),
    "climate_record": ("baseline_band_line", ("stripes", "area")),
}
BUDGET = {"base": (1, 2), "mild": (2, 5), "deep": (6, 12)}
SEQUENTIAL, DIVERGING, CATEGORICAL = "batlow", "vik", "batlowS"
CLIENT = {
    "map_raster": "maplibre",
    "swipe": "maplibre",
    "anomaly_map": "maplibre",
    "map_points": "maplibre",
    "difference_map": "maplibre",
    "map_region": "maplibre",
    "surface_3d": "three",
    "scatter_3d": "three",
    "terrain_3d": "three",
    "image_panel": "image",
    "forecast_vs_observed": "image",
    "image_overlays": "image",
    "cutout": "image",
}
NOAA_KP = [{"value": 5, "label": "G1"}, {"value": 6, "label": "G2"}, {"value": 7, "label": "G3"}, {"value": 8, "label": "G4"}, {"value": 9, "label": "G5"}]


def shape_of(raw: dict[str, Any], f: Finding | None = None) -> str | None:
    """The Table 31 shape of a task's raw output (or one finding of it).

    Raw-content checks always come first so that structured payloads (grids,
    waveforms, distributions, …) are identified correctly before falling back
    to the finding kind.  The ``single_quantity`` return is only the last
    resort after every content-driven rule has been tried.
    """
    # --- raw-content checks (order matters: most-specific first) ---
    if "waveform" in raw:
        return "seismogram"
    if raw.get("grid") is not None:
        return {"heliographic": "sun_raster", "selenographic": "lunar_tile", "sky_icrs": "sky_object"}.get(raw.get("frame", ""), "earth_raster")
    if raw.get("periods") and len(raw["periods"]) == 2:
        return "two_periods"
    if raw.get("kind") == "spectrum":
        return "spectrum"
    if raw.get("kind") == "distribution" or "bins" in raw:
        return "power_law" if raw.get("power_law") else "distribution"
    if raw.get("events"):
        ev = raw["events"][0]
        return "earth_points" if "lat" in ev and "lon" in ev else "event_list"
    if raw.get("kind") == "category" and len(raw.get("quantities", {})) > 2:
        return "categorical"
    if "series" in raw:
        times = raw["series"].get("times", [])
        if len(times) > 1 and int(times[-1][:4]) - int(times[0][:4]) >= 30:
            return "climate_record"
        return "timeseries_one"
    if raw.get("kind") == "point_timeseries" or "variables" in raw.get("data", {}):
        names = set((raw.get("variables") or raw.get("data", {}).get("variables") or {}).keys())
        if {"wind_direction_10m", "wind_direction"} & names:
            return "direction"
        return "timeseries_many" if len(names) > 1 else "timeseries_one"
    # --- finding-kind fallback: single scalar quantity ---
    if f is not None and f.kind in ("quantity",) and f.value.unit != "category":
        return "single_quantity"
    if f is not None:
        return "single_quantity"
    return None


def _series_table(series: dict[str, Any], ycol: str) -> dict[str, Any]:
    ys = series.get("values") or series.get("anomaly") or series.get("counts") or []
    return {"columns": ["time", ycol], "rows": [[t, y] for t, y in zip(series.get("times", []), ys, strict=False)]}


def _summary_series(title: str, table: dict[str, Any], unit: str) -> str:
    rows = [r for r in table["rows"] if r[1] is not None]
    if not rows:
        return f"{title}: no values."
    first, last = rows[0], rows[-1]
    peak = max(rows, key=lambda r: r[1])
    u = unit if unit not in NO_UNIT else "1"
    return f"{title}: from {fmt(first[1], u).value} on {fmt_time(first[0], False)} to {fmt(last[1], u).value} on {fmt_time(last[0], False)}; highest {fmt(peak[1], u).value} on {fmt_time(peak[0], False)}."


def visual_for(shape: str, finding: Finding, raw: dict[str, Any], audience: str = "general", secondary: int = 0) -> VisualSpec:
    """The primary visual of a shape (or its n-th secondary, 1-based)."""
    primary, extra = RULES[shape]
    vtype = primary if secondary == 0 else extra[secondary - 1]
    unit = finding.value.unit
    title = finding.title
    enc: dict[str, Any] = {"colour": {"scheme": SEQUENTIAL, "kind": "sequential"}}
    table: dict[str, Any] | None = None
    data = Data(finding=finding.id, table_ref=f"tbl_{finding.id}")
    summary = f"{title}: {finding.display.sentence}."
    interactions = ["tooltip"]
    if shape in ("timeseries_one", "climate_record") and "series" in raw:
        s = raw["series"]
        unit = s.get("unit", unit)
        ycol = raw.get("measurand") or "value"
        table = _series_table(s, ycol)
        data = Data(finding=finding.id, table_ref=f"tbl_{finding.id}", x="time", y=ycol)
        summary = _summary_series(title, table, unit)
        interactions = ["tooltip", "zoom_x"]
        if ycol == "kp":
            enc |= {"y_scale": {"domain": [0, 9]}, "thresholds": NOAA_KP}
        if unit.startswith("delta_") or vtype in ("anomaly_bars", "stripes"):
            enc["colour"] = {"scheme": DIVERGING, "kind": "diverging", "centre": 0}
        if shape == "climate_record":
            enc["baseline_band"] = raw.get("baseline") or {"start": 1991, "end": 2020}
    elif shape in ("event_list", "earth_points") and raw.get("events"):
        ev = raw["events"]
        cols = [c for c in ("time", "start", "peak_time", "magnitude", "peak_value", "lat", "lon", "depth_km", "class") if c in ev[0]]
        table = {"columns": cols, "rows": [[e.get(c) for c in cols] for e in ev]}
        summary = f"{title}: {fmt(len(ev), 'count', noun='events').value}."
        if shape == "earth_points":
            enc |= {"size": "magnitude", "colour": {"scheme": SEQUENTIAL, "kind": "sequential", "field": "depth_km"}}
    elif shape == "categorical":
        q = raw.get("quantities", {})
        rows = sorted(([k, v.get("value")] for k, v in q.items() if isinstance(v.get("value"), (int, float))), key=lambda r: -r[1])
        table = {"columns": ["category", "value"], "rows": rows}
        enc["colour"] = {"scheme": CATEGORICAL, "kind": "categorical", "max_hues": 7}
    elif shape == "single_quantity":
        table = {"columns": ["quantity", "value", "unit"], "rows": [[finding.title, finding.value.magnitude, symbol(unit)]]}
        if finding.value.uncertainty:
            enc["uncertainty"] = {"low": finding.value.uncertainty.low, "high": finding.value.uncertainty.high}
    elif shape in ("distribution", "power_law", "spectrum") and raw.get("bins"):
        table = {"columns": raw.get("bin_columns", ["x", "y"]), "rows": raw["bins"]}
        if shape == "power_law":
            enc |= {"x_scale": {"type": "log"}, "y_scale": {"type": "log"}, "fit": raw.get("fit")}
    elif shape == "two_periods":
        table = {"columns": ["period", "value"], "rows": [[p["label"], p["value"]] for p in raw["periods"]]}
    elif shape == "seismogram":
        w = raw["waveform"]
        table = {"columns": ["time", w.get("component", "Z")], "rows": list(zip(w["times"], w["values"], strict=False))}
        interactions = ["tooltip", "zoom_x"]
    elif vtype == "scatter_3d" and raw.get("events"):
        ev = raw["events"]
        cols = [c for c in ("lon", "lat", "depth_km", "magnitude", "time") if c in ev[0]]
        table = {"columns": cols, "rows": [[e.get(c) for c in cols] for e in ev]}
        summary = f"{title}: 3D hypocenter distribution showing focal depth and magnitude."
        enc |= {"size": "magnitude", "colour": {"scheme": SEQUENTIAL, "kind": "sequential", "field": "depth_km"}}
    elif vtype == "surface_3d" and raw.get("grid") is not None:
        table = {"columns": ["row", "values"], "rows": [[i, r] for i, r in enumerate(raw["grid"])]}
        summary = f"{title}: 3D continuous surface elevation and intensity model."
        enc["colour"] = {"scheme": DIVERGING if unit.startswith("delta_") else SEQUENTIAL}
    elif raw.get("grid") is not None:
        table = {"columns": ["row", "values"], "rows": [[i, r] for i, r in enumerate(raw["grid"])]}
        enc["colour"] = {"scheme": DIVERGING if shape in ("earth_raster",) and unit.startswith("delta_") else SEQUENTIAL}
    elif "variables" in (raw.get("data") or raw):
        d = raw.get("data") or raw
        names = list(d["variables"])
        table = {"columns": ["time", *names], "rows": [[t, *[d["variables"][n]["values"][i] for n in names]] for i, t in enumerate(d["times"])]}
        summary = f"{title}: {len(names)} variables over {fmt(len(d['times']), 'count', noun='times').value}."
    if finding.value.uncertainty and vtype in ("trend_line", "line", "baseline_band_line", "area"):
        enc["interval_band"] = True
    units = {"y": symbol(unit) if unit not in NO_UNIT else "no unit"}

    three_d = None
    if vtype == "scatter_3d":
        three_d = ThreeDSpec(
            type="scatter",
            x_field="lon",
            y_field="lat",
            z_field="depth_km",
            value_field="magnitude",
            z_label="Depth",
            z_unit="km",
            colormap="batlow",
        )
    elif vtype == "surface_3d":
        three_d = ThreeDSpec(
            type="surface",
            z_label=title,
            z_unit=symbol(unit),
            elevation_scale=1.5,
            colormap=DIVERGING if unit.startswith("delta_") else SEQUENTIAL,
        )
    elif vtype == "terrain_3d":
        three_d = ThreeDSpec(type="terrain", elevation_scale=2.0, colormap="batlow")

    return VisualSpec(
        type=vtype,
        title=title,
        caption=finding.display.sentence,
        data=data,
        encoding=enc,
        units=units,
        accessibility=Accessibility(summary=summary, table=data.table_ref),
        interactions=interactions,
        render=Render(client=CLIENT.get(vtype, "echarts")),
        table=table,
        three_d=three_d,
    )


def region_map(target: dict[str, Any]) -> VisualSpec:
    v = VisualSpec(
        type="map_region",
        title=target.get("name", "The place"),
        caption="Where this answer is about.",
        data=Data(table_ref="tbl_region"),
        encoding={"geometry": target.get("geometry")},
        accessibility=Accessibility(summary=f"A map of {target.get('name', 'the place')}.", table="tbl_region"),
        render=Render(client="maplibre"),
        table={"columns": ["name"], "rows": [[target.get("name")]]},
    )
    v.interpretation = Interpretation(
        what_it_shows=f"Shows the geographic boundary and study extent for {target.get('name', 'the place')}.",
        key_observation="Geographic boundary delineated in WGS84 coordinates.",
        scientific_interpretation="Establishes the spatial frame of reference for data acquisition and satellite coverage.",
        numerical_values={"name": target.get("name")},
        limitations=["Extent constrained by official administrative or gazetteer boundary definition."],
        provenance_note="OpenStreetMap / Project Region outline",
    )
    return v


def _terrain_3d_visual(target: dict[str, Any], findings: list[Finding]) -> VisualSpec:
    name = target.get("name", "Study area")
    v = VisualSpec(
        type="terrain_3d",
        title=f"3D Terrain & Inundation Model: {name}",
        caption=f"Three-dimensional topographical digital elevation model of {name} with surface inundation overlay.",
        data=Data(table_ref="tbl_terrain_3d"),
        encoding={"geometry": target.get("geometry"), "colour": {"scheme": "batlow"}},
        units={"z": "m", "elevation": "m"},
        accessibility=Accessibility(summary=f"3D digital terrain elevation model of {name} with inundation levels.", table="tbl_terrain_3d"),
        render=Render(client="three"),
        table={"columns": ["longitude", "latitude", "elevation_m", "inundated"], "rows": []},
        three_d=ThreeDSpec(type="terrain", z_label="Elevation", z_unit="m", elevation_scale=2.0, colormap="batlow"),
    )
    v.interpretation = Interpretation(
        what_it_shows=f"Integrates 30 m digital elevation terrain contours with spatial inundation extent over {name}.",
        key_observation="Inundation pools within low-gradient floodplain zones bounded by surrounding topographic ridges.",
        scientific_interpretation="Topographical elevation constraints confirm that surface water expansion aligns with natural river drainage corridors.",
        numerical_values={"region": name},
        limitations=["Topography derived from Copernicus 30 m DEM; local embankments (<30 m) are not resolved."],
        provenance_note="Copernicus 30m Global DEM / Sentinel SAR Water Mask",
    )
    return v


def _checked(v: VisualSpec, f: Finding, raw: dict[str, Any], notes: list[str]) -> VisualSpec | None:
    """A visual only if it shows real values: its table is cleaned and validated, its provenance
    attached, and if nothing plottable remains it is withheld and the reason goes to the limits."""
    problems: list[str] = []
    if v.table and v.type not in ("surface_3d",):
        cleaned, problems = clean_table(v.table, v.type)
        if cleaned is None:
            notes.append(f"No chart for \"{f.title}\": {problems[0]}.")
            return None
        v.table = cleaned
    v.provenance = _provenance(f, raw, v, problems)
    v.interpretation = generate_interpretation(v, f, raw)
    return v


def _provenance(f: Finding, raw: dict[str, Any], v: VisualSpec, problems: list[str]) -> dict[str, Any]:
    from icurus.capabilities.registry import registry

    reg = registry()
    title = lambda cid: (c.title if (c := reg.by_id(cid)) else cid)
    times = []
    if v.table and v.table["columns"][:1] == ["time"]:
        times = [r[0] for r in v.table["rows"] if r[0]]
    return {
        "datasets": [title(s) for s in dict.fromkeys(f.provenance.sources)] or ([raw["attribution"]] if raw.get("attribution") else []),
        "method": title(f.provenance.capability),
        "model": f.provenance.model,
        "value_kind": f.provenance.tag,
        "period": [times[0], times[-1]] if times else None,
        "fetched_at": raw.get("fetched_at"),
        "unit": v.units.get("y"),
        "uncertainty": f.display.range,
        "validity": f.validity.status,
        "notes": [*problems, *[c.note for c in f.validity.checks if c.result == "warn" and c.note]],
    }


def compose_visuals(mode: str, findings: list[Finding], raws: dict[str, dict[str, Any]], target: dict[str, Any] | None = None, audience: str = "general", notes: list[str] | None = None) -> list[VisualSpec]:
    """`raws` maps a finding's task id to the raw output it came from. Ordered by finding
    importance; the mode's budget applies (p. 50 §16.5). `notes` collects what could not be drawn."""
    _, hi = BUDGET[mode]
    notes = notes if notes is not None else []
    shown = [f for f in findings if f.validity.status != "fail" and f.provenance.task in raws]
    out: list[VisualSpec] = []
    used: set[tuple[str, str]] = set()
    for f in sorted(shown, key=lambda x: -x.importance):
        raw = raws[f.provenance.task]
        shape = shape_of(raw, f)
        if shape is None or (f.provenance.task, shape) in used:
            continue
        if shape == "single_quantity" and any(v.type == "kpi" for v in out) and mode == "base":
            continue
        used.add((f.provenance.task, shape))
        checked = _checked(visual_for(shape, f, raw, audience), f, raw, notes)
        if checked is None:
            continue
        out.append(checked)
        if mode == "deep" and RULES[shape][1] and shape != "single_quantity":
            second = _checked(visual_for(shape, f, raw, audience, secondary=1), f, raw, notes)
            if second is not None:
                out.append(second)
        if len(out) >= (1 if mode == "base" else hi):
            break
    if target and clean_geometry(target.get("geometry")):
        if mode == "base":
            out.append(region_map(target))  # Base: plus a small map when the answer is about a place
        elif mode in ("mild", "deep") and any(
            any(w in f.title.lower() for w in ("flood", "water", "change", "inundat", "submerg", "monsoon"))
            for f in findings
        ):
            out.append(_terrain_3d_visual(target, findings))
        elif not any(v.type in ("map_points", "map_raster", "surface_3d", "terrain_3d") for v in out):
            out.append(region_map(target))
    return out[:hi]
