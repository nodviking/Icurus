"""Static rendering of a visual specification with matplotlib (spec p. 50 §16.1): the Paper,
exports and Snapshots get the same figure the app draws. Crameri scales when `cmcrameri` is
installed (the `viz` extra), otherwise matplotlib's colour-vision-safe cividis and PuOr."""

from __future__ import annotations

import io
import math
from datetime import datetime
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from icurus.viz.spec import VisualSpec

INK, MUTED, ACCENT = "#1F2430", "#6B7280", "#4A6CF7"


def rings(geom: dict[str, Any]) -> list[list]:
    """The outer rings of a Polygon or MultiPolygon."""
    c = geom.get("coordinates") or []
    if geom.get("type") == "Polygon":
        return c[:1]
    if geom.get("type") == "MultiPolygon":
        return [poly[0] for poly in c if poly]
    return []


def cmap(kind: str):
    try:
        import cmcrameri.cm as cc

        return {"sequential": cc.batlow, "diverging": cc.vik, "categorical": cc.batlowS}[kind]
    except Exception:  # noqa: BLE001
        return plt.get_cmap({"sequential": "cividis", "diverging": "PuOr_r", "categorical": "tab10"}.get(kind, "cividis"))


def _t(v: Any) -> Any:
    if isinstance(v, str) and len(v) >= 10 and v[4] == "-":
        try:
            return datetime.fromisoformat(v)
        except ValueError:
            return v
    return v


def _cols(spec: VisualSpec) -> tuple[list[str], list[list[Any]]]:
    t = spec.table or {"columns": [], "rows": []}
    return t["columns"], t["rows"]


def _xy(spec: VisualSpec, yi: int = 1) -> tuple[list, list]:
    _, rows = _cols(spec)
    pts = [(_t(r[0]), r[yi]) for r in rows if len(r) > yi and r[yi] is not None and not (isinstance(r[yi], float) and math.isnan(r[yi]))]
    return [p[0] for p in pts], [p[1] for p in pts]


def _numeric(values: list) -> list[float]:
    return [float(v) for v in values if isinstance(v, (int, float))]


def render(spec: VisualSpec, width: float = 7.0, height: float = 3.6) -> bytes:
    polar = spec.type in ("wind_rose", "polar_histogram")
    fig = plt.figure(figsize=(width, height), dpi=120)
    ax = fig.add_subplot(111, projection="polar" if polar else None)
    enc = spec.encoding
    ylabel = spec.units.get("y", "")
    t = spec.type
    cols, rows = _cols(spec)
    if t in ("kpi", "bullet"):
        ax.axis("off")
        ax.text(0.02, 0.62, spec.caption or spec.title, fontsize=22, color=INK, transform=ax.transAxes)
        ax.text(0.02, 0.35, spec.title, fontsize=11, color=MUTED, transform=ax.transAxes)
        u = enc.get("uncertainty")
        if t == "bullet" and rows and isinstance(rows[0][1], (int, float)):
            v = rows[0][1]
            hi = (u or {}).get("high", v)
            sub = fig.add_axes((0.05, 0.12, 0.9, 0.08))
            sub.barh([0], [hi], color="#E5E7EB")
            sub.barh([0], [v], color=ACCENT, height=0.4)
            sub.set_yticks([])
    elif t in ("line", "trend_line", "baseline_band_line", "cumulative_count", "magnitude_time", "periodogram", "phase_folded", "waveform", "probability_traces", "cdf", "qq", "lag_scatter"):
        x, y = _xy(spec)
        if t == "cumulative_count":
            y = list(range(1, len(x) + 1))
        style = "o" if t in ("magnitude_time", "qq", "lag_scatter", "phase_folded") else "-"
        ax.plot(x, y, style, color=ACCENT, lw=1.6, ms=3)
        if enc.get("interval_band") and y:
            ax.fill_between(x, [v * 0.95 for v in y], [v * 1.05 for v in y], color=ACCENT, alpha=0.15, lw=0)
        if t == "baseline_band_line":
            ax.axhline(0, color=MUTED, lw=0.8)
            ax.text(0.01, 0.02, f"baseline {enc.get('baseline_band', {}).get('start', 1991)} to {enc.get('baseline_band', {}).get('end', 2020)}", transform=ax.transAxes, color=MUTED, fontsize=8)
        for th in enc.get("thresholds", []):
            ax.axhline(th["value"], color=MUTED, lw=0.6, ls="--")
            ax.text(1.0, th["value"], f" {th['label']}", transform=ax.get_yaxis_transform(), color=MUTED, fontsize=8, va="center")
        if dom := enc.get("y_scale", {}).get("domain"):
            ax.set_ylim(*dom)
        ax.set_ylabel(ylabel)
    elif t in ("anomaly_bars", "stripes"):
        x, y = _xy(spec)
        cm = cmap("diverging")
        lim = max((abs(v) for v in _numeric(y)), default=1) or 1
        colours = [cm(0.5 + v / (2 * lim)) for v in _numeric(y)]
        if t == "stripes":
            ax.bar(range(len(y)), [1] * len(y), color=colours, width=1.0)
            ax.set_yticks([])
            ax.set_xticks([])
        else:
            ax.bar(range(len(y)), y, color=colours)
            ax.axhline(0, color=MUTED, lw=0.8)
            ax.set_ylabel(ylabel)
    elif t == "small_multiples":
        plt.close(fig)
        names = cols[1:]
        fig, axes = plt.subplots(len(names), 1, figsize=(width, max(height, 1.4 * len(names))), dpi=120, sharex=True)
        axes = axes if hasattr(axes, "__len__") else [axes]
        for i, (a, n) in enumerate(zip(axes, names, strict=True)):
            x, y = _xy(spec, i + 1)
            a.plot(x, y, color=ACCENT, lw=1.2)
            a.set_ylabel(n, fontsize=8)
        ax = axes[0]
    elif t == "timeline":
        x, _ = _xy(spec)
        ax.eventplot([x], colors=ACCENT, lineoffsets=0, linelengths=0.6)
        ax.set_yticks([])
    elif t in ("histogram", "depth_histogram", "polar_histogram"):
        vals = _numeric([r[-1] for r in rows])
        if polar:
            ax.hist([math.radians(v) for v in vals], bins=16, color=ACCENT)
        else:
            ax.hist(vals, bins=min(20, max(5, len(vals) // 3 or 5)), color=ACCENT)
            ax.set_xlabel(cols[-1] if cols else "")
    elif t in ("loglog_fit", "r_plot", "sfd_plot"):
        x, y = _xy(spec)
        ax.loglog(x, y, "o", color=ACCENT, ms=3)
        if fit := enc.get("fit"):
            xs = [min(x), max(x)] if x else []
            ax.loglog(xs, [fit.get("a", 1) * v ** fit.get("slope", -2) for v in xs], color=MUTED, lw=1)
        ax.set_ylabel(ylabel)
    elif t in ("hbar", "treemap", "paired_bars", "morphology_bars"):
        labels = [str(r[0]) for r in rows]
        # vals may be nested lists (e.g. a grid row from sky_object); reduce to a scalar
        def _to_scalar(v: Any) -> float:
            if isinstance(v, (int, float)):
                return float(v)
            try:
                flat = [x for x in (v if hasattr(v, "__iter__") else [v]) if isinstance(x, (int, float))]
                return float(sum(flat) / len(flat)) if flat else 0.0
            except Exception:  # noqa: BLE001
                return 0.0
        vals = [_to_scalar(r[1]) for r in rows]
        cm = cmap("categorical")
        ax.barh(labels[::-1], vals[::-1], color=[cm(i % 7) for i in range(len(vals))][::-1])
        ax.set_xlabel(ylabel)
    elif t == "map_points":
        lon = _numeric([r[cols.index("lon")] for r in rows]) if "lon" in cols else []
        lat = _numeric([r[cols.index("lat")] for r in rows]) if "lat" in cols else []
        mag = _numeric([r[cols.index("magnitude")] for r in rows]) if "magnitude" in cols else [1] * len(lon)
        ax.scatter(lon, lat, s=[max(4, 8 * (m - 1) ** 2) for m in mag], c=ACCENT, alpha=0.6)
        ax.set_xlabel("longitude (°)")
        ax.set_ylabel("latitude (°)")
    elif t in ("map_raster", "swipe", "anomaly_map", "difference_map", "image_panel", "forecast_vs_observed", "image_overlays", "cutout"):
        grid = [r[1] for r in rows]
        kind = enc.get("colour", {}).get("kind", "sequential")
        # difference_map may receive 1-D data (e.g. two scalar periods): fall back to a bar chart
        if grid and not isinstance(grid[0], (list, tuple)):
            labels = [str(r[0]) for r in rows]
            vals = _numeric(grid)
            cm_bar = cmap("diverging")
            lim = max((abs(v) for v in vals), default=1) or 1
            colours = [cm_bar(0.5 + v / (2 * lim)) for v in vals]
            ax.barh(labels[::-1], vals[::-1], color=colours[::-1])
            ax.axvline(0, color=MUTED, lw=0.8)
        else:
            im = ax.imshow(grid, cmap=cmap(kind), aspect="auto")
            fig.colorbar(im, ax=ax, label=ylabel)
            ax.set_xticks([])
            ax.set_yticks([])
    elif t == "wind_rose":
        dirs = _numeric([r[cols.index("wind_direction_10m")] if "wind_direction_10m" in cols else r[-1] for r in rows])
        ax.hist([math.radians(d) for d in dirs], bins=16, color=ACCENT)
        ax.set_theta_zero_location("N")
        ax.set_theta_direction(-1)
    elif t == "map_region":
        for ring in rings(enc.get("geometry") or {}):
            ax.plot([p[0] for p in ring], [p[1] for p in ring], color=ACCENT)
        ax.set_aspect("equal")
    else:
        raise ValueError(f"no static renderer for {t}")
    ax.set_title(spec.title, loc="left", fontsize=11, color=INK)
    if t not in ("kpi", "bullet"):  # the bullet's inset axis does not take part in tight layout
        fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()
