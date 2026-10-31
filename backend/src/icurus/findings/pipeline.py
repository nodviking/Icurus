"""The eight post-processing stages (spec p. 48 §15.2, Fig. 6): ingest, normalise, derive,
uncertainty, validity, interpret, rank, format. Input: a task's raw output and the capability that
made it. Output: findings."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from icurus.capabilities.descriptor import CapabilityDescriptor
from icurus.engine.errors import EngineError
from icurus.findings import lexicons
from icurus.findings.format import fmt
from icurus.findings.model import DataRef, Display, Finding, Provenance, Uncertainty, Validity, Value
from icurus.findings.units import convert, normalise

TITLES = {
    "latest": "Latest value", "mean": "Mean", "items": "Number of items", "largest_magnitude": "Largest magnitude",
    "slope": "Trend", "p_value": "Chance the trend is noise", "anomaly": "Departure from the baseline", "z_score": "Standardised anomaly",
    "mean_anomaly": "Mean departure from the baseline", "b_value": "Gutenberg-Richter b-value", "mc": "Completeness magnitude",
    "energy": "Seismic energy released", "rate_slope": "Change in the monthly earthquake rate", "mean_rate": "Mean earthquakes per month",
    "event_count": "Number of events", "flare_count": "Number of flares", "peak_class": "Strongest flare", "peak_flux": "Peak X-ray flux",
    "scale": "NOAA scale", "peak": "Peak value", "rank": "Rank in the record", "peak_heat_index": "Highest heat index", "n": "Sample size",
}  # fmt: skip
# quantities that describe the method rather than the answer; kept as findings but ranked low
AUXILIARY = {"mk_s", "mk_z", "lag1_autocorrelation", "b_sigma", "n", "months", "longest_samples", "events", "largest_event_share", "mc"}
NOUNS = {"event_count": "events", "flare_count": "flares", "n": "values", "months": "months", "events": "earthquakes", "days_at_least_as_strong": "days"}


@dataclass
class TaskOutput:
    capability: CapabilityDescriptor
    raw: dict[str, Any]
    task_id: str | None = None
    ask_index: int | None = None
    sources: list[str] = field(default_factory=list)


Validator = Callable[[Finding, TaskOutput], Validity]


# 3. derive, for data products: the statistics an ask about the data itself needs
def derive_data(raw: dict[str, Any]) -> dict[str, Any]:
    from icurus.algorithms import q

    kind, d = raw["kind"], raw["data"]
    quantities: dict[str, Any] = {}
    if kind in ("index_series", "flux_timeseries") and d.get("values"):
        vals = [(t, v) for t, v in zip(d["times"], d["values"], strict=True) if v is not None]
        if vals:
            peak_t, peak = max(vals, key=lambda x: x[1])
            last_t, last = vals[-1]
            u = d.get("unit", "1")
            quantities = {"latest": q(last, u, at=last_t), "peak": q(peak, u, at=peak_t), "mean": q(sum(v for _, v in vals) / len(vals), u), "n": q(len(vals), "count")}
        series = {"times": d["times"], "values": d["values"], "unit": d.get("unit", "1")}
        return {"kind": kind, "quantities": quantities, "series": series, "measurand": d.get("measurand")}
    if kind == "point_timeseries" and d.get("variables"):
        for name, v in d["variables"].items():
            vals = [(t, x) for t, x in zip(d["times"], v["values"], strict=True) if x is not None]
            if vals:
                quantities[f"{name}_latest"] = q(vals[-1][1], v["unit"], at=vals[-1][0])
                pt, pv = max(vals, key=lambda x: x[1])
                quantities[f"{name}_peak"] = q(pv, v["unit"], at=pt)
        return {"kind": kind, "quantities": quantities}
    if kind == "event_catalogue":
        ev = d.get("events", [])
        mags = [e["magnitude"] for e in ev if e.get("magnitude") is not None]
        quantities = {"events": q(len(ev), "count"), "largest_magnitude": q(max(mags) if mags else None, "1")}
        return {"kind": kind, "quantities": quantities, "events": ev}
    if kind in ("station_list", "object_list", "object_list_with_geometry", "text_records"):
        items = d.get("stations") or d.get("objects") or d.get("records") or []
        return {"kind": kind, "quantities": {"items": q(len(items), "count")}}
    if kind == "gridded_field_2d" and d.get("points"):
        vals = [p[2] for p in d["points"]]
        return {"kind": kind, "quantities": {"peak": q(max(vals), d.get("unit", "1")), "mean": q(sum(vals) / len(vals), d.get("unit", "1"))}}
    return {"kind": kind, "quantities": quantities}


# 1. ingest
def ingest(out: TaskOutput) -> dict[str, Any]:
    raw = out.raw
    if "data" in raw and "source" in raw:  # a data product: derive what the ask needs from it
        return derive_data(raw)
    schema = out.capability.output_schema
    required = schema.get("required", ["quantities"] if out.capability.kind in ("algorithm", "composite", "model") else [])
    missing = [k for k in required if k not in raw]
    if missing:
        raise EngineError("invalid_output", f"{out.capability.id} returned no {', '.join(missing)}.")
    return raw


# 2. normalise, 3. derive, 4. uncertainty
def _quantity(name: str, q: dict[str, Any]) -> tuple[Any, str, dict | None]:
    v, unit = q.get("value"), q.get("unit", "1")
    unc = q.get("uncertainty")
    if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
        nv, nu = normalise(float(v), unit)
        if nu != unit and unc:
            unc = {**unc, "low": convert(unc["low"], unit, nu) if unc.get("low") is not None else None, "high": convert(unc["high"], unit, nu) if unc.get("high") is not None else None}
        v, unit = (int(v) if unit == "count" else nv), nu
    return v, unit, unc


# 6. interpret
def interpret(name: str, value: Any, q: dict[str, Any]) -> str | None:
    if not isinstance(value, (int, float)):
        if name == "scale" and isinstance(value, str):
            return q.get("word")
        return None
    if name == "p_value":
        return lexicons.trend_p(value)
    if name in ("z_score", "mean_z_score"):
        return lexicons.anomaly_z(value)
    if name.endswith("probability") and 0 <= value <= 1:
        return lexicons.probability(value)
    return None


# 7. rank
def importance(name: str, f: Finding, raw: dict[str, Any], asked: bool) -> float:
    relevance = (1.0 if asked else 0.5) * (0.3 if name in AUXILIARY else 1.0)
    effect = 0.5
    qs = raw.get("quantities", {})
    if "z_score" in qs and isinstance(qs["z_score"].get("value"), (int, float)):
        effect = min(1.0, abs(qs["z_score"]["value"]) / 3)
    elif "p_value" in qs and isinstance(qs["p_value"].get("value"), (int, float)):
        effect = 1.0 - min(1.0, qs["p_value"]["value"])
    confidence = {"pass": 1.0, "warn": 0.7, "fail": 0.2, "unchecked": 0.8}[f.validity.status]
    return round(relevance * effect * confidence, 4)


def hints(kind: str, unit: str, cap: CapabilityDescriptor) -> list[str]:
    h = ["kpi"] if kind in ("quantity", "category") else []
    if kind in ("series",):
        h.append("timeseries")
    if kind == "event_list":
        h.append("timeline")
    if cap.frames and "earth_geographic" in cap.frames and kind == "field":
        h.append("map_raster")
    return h


def process(out: TaskOutput, audience: str = "general", locale: str = "international", validator: Validator | None = None) -> list[Finding]:
    """One task's raw output to findings, through the eight stages."""
    raw = ingest(out)
    cap = out.capability
    prov = Provenance(tag=cap.provenance_tag, capability=cap.id, task=out.task_id, sources=out.sources)
    findings: list[Finding] = []
    for name, q in (raw.get("quantities") or {}).items():
        value, unit, unc = _quantity(name, q)
        kind = "category" if unit == "category" else "quantity"
        d = fmt(value, unit, unc, audience, locale, noun=NOUNS.get(name))
        f = Finding(
            ask_index=out.ask_index,
            kind=kind,
            title=TITLES.get(name, name.replace("_", " ").capitalize()) + (f" of {raw['measurand'].replace('_', ' ')}" if raw.get("measurand") and name in ("latest", "peak", "mean") else ""),
            value=Value(magnitude=value, unit=unit, uncertainty=Uncertainty(**unc) if unc else None),
            display=Display(value=d.value, range=d.range, sentence=d.sentence, words=interpret(name, value, q)),
            provenance=prov,
            data_ref=DataRef(table=f"{out.task_id or cap.id}.quantities.{name}"),
            visual_hints=hints(kind, unit, cap),
        )
        findings.append(f)
    if "series" in raw:
        s = raw["series"]
        unit = s.get("unit", "1")
        n = len(s.get("times", []))
        d = fmt(n, "count", noun="values")
        findings.append(Finding(ask_index=out.ask_index, kind="series", title="Series", value=Value(magnitude=n, unit="count"), display=Display(value=d.value, sentence=f"a series of {d.value} in {unit}"), provenance=prov, data_ref=DataRef(table=f"{out.task_id or cap.id}.series"), visual_hints=["timeseries"]))
    if "events" in raw:
        n = len(raw["events"])
        d = fmt(n, "count", noun="events")
        findings.append(Finding(ask_index=out.ask_index, kind="event_list", title="Events", value=Value(magnitude=n, unit="count"), display=Display(value=d.value, sentence=d.sentence), provenance=prov, data_ref=DataRef(table=f"{out.task_id or cap.id}.events"), visual_hints=["timeline"]))
    ranked = []
    for f in findings:
        if validator is not None:  # 5. validity (WP-17)
            f = f.model_copy(update={"validity": validator(f, out)})
        name = f.data_ref.table.rsplit(".", 1)[-1] if f.data_ref.table else ""
        ranked.append(f.model_copy(update={"importance": importance(name, f, raw, out.ask_index is not None)}))
    # 8. format happened above; order by importance
    return sorted(ranked, key=lambda f: -f.importance)
