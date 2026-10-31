"""The visual specification (spec p. 50 §16.2): neutral, rendered by the app (ECharts, MapLibre) and
by the backend (matplotlib) from the same JSON. G-31: the data table every visual links to (N-07)
travels in `table`, so a spec and its data are one record."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from icurus.core.ids import short_id

VisualType = Literal[
    "kpi", "bullet", "line", "anomaly_bars", "trend_line", "small_multiples", "lag_scatter", "timeline", "magnitude_time", "cumulative_count",
    "histogram", "cdf", "qq", "loglog_fit", "r_plot", "periodogram", "phase_folded", "map_raster", "swipe", "anomaly_map", "map_points",
    "depth_histogram", "image_panel", "forecast_vs_observed", "image_overlays", "sfd_plot", "cutout", "morphology_bars", "waveform",
    "probability_traces", "hbar", "treemap", "paired_bars", "difference_map", "wind_rose", "polar_histogram", "baseline_band_line", "stripes",
    "map_region", "surface_3d", "scatter_3d", "terrain_3d", "heatmap", "area", "comparison_bars",
]  # fmt: skip


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Data(_M):
    finding: str | None = None
    table_ref: str | None = None
    x: str | None = None
    y: str | None = None
    z: str | None = None


class Accessibility(_M):
    summary: str
    table: str | None = None


class Render(_M):
    client: Literal["echarts", "three", "maplibre", "image"] = "echarts"
    static: Literal["matplotlib"] = "matplotlib"


class Interpretation(_M):
    what_it_shows: str
    key_observation: str
    scientific_interpretation: str
    numerical_values: dict[str, Any] = Field(default_factory=dict)
    limitations: list[str] = Field(default_factory=list)
    provenance_note: str | None = None


class ThreeDSpec(_M):
    type: Literal["surface", "scatter", "terrain", "mesh", "volume"] = "surface"
    x_field: str | None = None
    y_field: str | None = None
    z_field: str | None = None
    value_field: str | None = None
    z_label: str | None = None
    z_unit: str | None = None
    elevation_scale: float = 1.0
    colormap: str = "batlow"
    camera: dict[str, float] | None = None


class VisualSpec(_M):
    id: str = Field(default_factory=lambda: short_id("v_", 8))
    type: VisualType
    title: str
    caption: str = ""
    data: Data = Field(default_factory=Data)
    encoding: dict[str, Any] = Field(default_factory=dict)
    units: dict[str, str] = Field(default_factory=dict)
    accessibility: Accessibility
    interactions: list[str] = Field(default_factory=lambda: ["tooltip"])
    render: Render = Field(default_factory=Render)
    table: dict[str, Any] | None = None  # {"columns": [...], "rows": [[...]]}
    # where the numbers come from: dataset, method, kind of value, period, range and data problems
    provenance: dict[str, Any] | None = None
    # Data-grounded scientific explanation for this specific visualization (Section 7)
    interpretation: Interpretation | None = None
    # 3D configuration when supported by the underlying data
    three_d: ThreeDSpec | None = None
