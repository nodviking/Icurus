"""Trust and validity (spec p. 56 §19): eight domain-neutral checks, run where the capability
declares them, and the grade of an answer computed by rules from its key findings. The language
model never adjusts a grade; explanations carry none."""

from __future__ import annotations

import math
from typing import Any

from icurus.findings.model import Check, Finding, Validity
from icurus.findings.pipeline import TaskOutput

NAMES = {
    "V-01": ("Data coverage", "Valid pixel share; station uptime; days missing in a series; scenes within the window."),
    "V-02": ("Observation conditions", "Cloud and shadow for optical; illumination for lunar tiles; noise for seismic stations; instrument flags for SDO."),
    "V-03": ("Model validity domain", "Sensor, resolution, region and date within the model's training; input statistics within the training range."),
    "V-04": ("Physical plausibility", "Values inside physical bounds (NDVI in -1 to 1, Kp in 0 to 9, SST between -2 and 36 °C)."),
    "V-05": ("Cross-source agreement", "An independent source agrees within tolerance (GISTEMP against ERA5; picks against the catalogue)."),
    "V-06": ("Temporal representativeness", "Season matched in comparisons; at least 10 points for a trend; 30 years for climate normals."),
    "V-07": ("Method sensitivity", "The result is stable when thresholds change within reasonable bounds."),
    "V-08": ("Known confounders", "Domain alternatives: the land checks CC-1 to CC-8; quarry blasts and network changes for seismicity; sensor transitions for SST."),
}
GRADE_RULES = [
    ("A", "Robust", "Every applicable check passes on the key findings, with independent agreement where a second source exists."),
    ("B", "Good", "At most two warnings and no failed check on a key finding."),
    ("C", "Fragile", "More warnings, a check that could not run, or a model prediction without an independent check."),
    ("D", "Unreliable", "A key finding fails a check."),
]
# physical bounds by measurand (V-04)
BOUNDS: dict[str, tuple[float, float]] = {
    "kp": (0, 9), "index_value": (-1, 1), "temperature": (-90, 60), "sea_surface_temperature": (-2, 36), "probability": (0, 1),
    "flare_probability": (0, 1), "aurora_probability": (0, 100), "magnitude": (-2, 10), "b_value": (0.3, 3.0), "area": (0, math.inf),
    "event_count": (0, math.inf), "humidity": (0, 100), "precipitation": (0, 2000), "wind_speed": (0, 120), "concentration_co2": (250, 600),
    "solar_wind_speed": (100, 3000), "xray_flux": (1e-9, 1e-2), "morphology_fraction": (0, 1),
}  # fmt: skip
UNIT_BOUNDS = {"percent": (0, 100), "count": (0, math.inf), "km^2": (0, math.inf), "1/km^2": (0, math.inf)}
NOT_OFFICIAL = "Forecasts and research model outputs are not official warnings."


def _c(cid: str, result: str, note: str) -> Check:
    return Check(id=cid, result=result, note=note)


def _series_values(raw: dict[str, Any]) -> list:
    if "series" in raw:
        return raw["series"].get("values") or raw["series"].get("anomaly") or raw["series"].get("counts") or []
    d = raw.get("data") or {}
    return d.get("values") or []


def v01(f: Finding, out: TaskOutput) -> Check:
    raw = out.raw
    q = raw.get("quantities", {})
    if "valid_fraction" in q or "valid_fraction" in raw:
        vf = float((q.get("valid_fraction") or {}).get("value", raw.get("valid_fraction", 1)))
        r = "pass" if vf >= 0.9 else "warn" if vf >= 0.5 else "fail"
        return _c("V-01", r, f"Valid data covers {round(vf * 100)}% of the area")
    vals = _series_values(raw)
    if vals:
        missing = sum(v is None for v in vals) / len(vals)
        r = "pass" if missing < 0.1 else "warn" if missing < 0.5 else "fail"
        return _c("V-01", r, f"{round(missing * 100)}% of the series is missing")
    if "events" in raw:
        return _c("V-01", "pass", f"{len(raw['events'])} events in the window") if raw["events"] else _c("V-01", "warn", "No events in the window")
    return _c("V-01", "not_applicable", "No coverage measure for this output")


def v02(f: Finding, out: TaskOutput) -> Check:
    stats = out.raw.get("input_stats") or {}
    if "cloud_fraction" in stats:
        cf = float(stats["cloud_fraction"])
        return _c("V-02", "pass" if cf < 0.2 else "warn" if cf < 0.5 else "fail", f"Cloud {round(cf * 100)}%")
    checks = out.raw.get("checks")
    if isinstance(checks, list):
        cc1 = next((c for c in checks if c.get("id") == "CC-1"), None)
        if cc1:
            return _c("V-02", {"pass": "pass", "warn": "warn", "fail": "fail"}.get(cc1["status"], "could_not_run"), cc1.get("reason", ""))
    return _c("V-02", "not_applicable", "No observation conditions recorded")


def v03(f: Finding, out: TaskOutput) -> Check:
    cc7 = next((c for c in out.raw.get("checks") or [] if isinstance(c, dict) and c.get("id") == "CC-7"), None)
    if cc7:  # the land engine's model domain check (WP-12)
        return _c("V-03", {"pass": "pass", "warn": "warn", "fail": "fail"}.get(cc7["status"], "could_not_run"), cc7.get("reason", ""))
    if out.capability.kind != "model":
        return _c("V-03", "not_applicable", "Not a model prediction")
    warn = [w for w in out.raw.get("warnings", []) if any(k in str(w).lower() for k in ("domain", "training", "range", "out of distribution"))]
    if warn:
        return _c("V-03", "warn", str(warn[0]))
    return _c("V-03", "pass", "Inputs within the declared training domain")


def v04(f: Finding, out: TaskOutput) -> Check:
    v = f.value.magnitude
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return _c("V-04", "not_applicable", "Not a number")
    m = out.raw.get("measurand") or (out.capability.measurands[0] if len(out.capability.measurands) == 1 else None)
    if m == "temperature" and "sea_surface" in out.capability.objects:
        m = "sea_surface_temperature"
    lo, hi = BOUNDS.get(m or "", UNIT_BOUNDS.get(f.value.unit, (-math.inf, math.inf)))
    if not math.isfinite(float(v)):
        return _c("V-04", "fail", "The value is not finite")
    ok = lo <= float(v) <= hi
    if lo == -math.inf and hi == math.inf:
        return _c("V-04", "not_applicable", "No physical bounds known for this quantity")
    return _c("V-04", "pass" if ok else "fail", "Inside physical bounds" if ok else f"{v} is outside {lo} to {hi}")


def v06(f: Finding, out: TaskOutput) -> Check:
    raw = out.raw
    if raw.get("kind") == "trend_estimate":
        n = int((raw.get("quantities", {}).get("n") or raw.get("quantities", {}).get("months") or {}).get("value") or 0)
        return _c("V-06", "pass" if n >= 10 else "fail", f"{n} points in the trend; at least 10 are needed")
    if raw.get("kind") == "anomaly":
        years = int((raw.get("baseline") or {}).get("min_years", 0))
        return _c("V-06", "pass" if years >= 30 else "warn", f"The baseline has {years} years per calendar period; normals use 30")
    return _c("V-06", "not_applicable", "No time comparison")


def v07(f: Finding, out: TaskOutput) -> Check:
    q = out.raw.get("quantities", {})
    metrics = {m["name"]: m["value"] for m in out.raw.get("metrics", []) if isinstance(m, dict) and "name" in m}
    lo = (q.get("water_area_at_p0.4") or {}).get("value", metrics.get("water_area_at_p0.4"))
    hi = (q.get("water_area_at_p0.6") or {}).get("value", metrics.get("water_area_at_p0.6"))
    if lo and hi:
        spread = abs(lo - hi) / max(abs(lo), abs(hi))
        return _c("V-07", "pass" if spread <= 0.2 else "warn" if spread <= 0.5 else "fail", f"Area changes by {round(spread * 100)}% between thresholds 0.4 and 0.6")
    return _c("V-07", "not_applicable", "No threshold sensitivity for this output")


def v08(f: Finding, out: TaskOutput) -> Check:
    raw = out.raw
    if isinstance(raw.get("checks"), list):
        bad = [c for c in raw["checks"] if c.get("status") in ("fail", "warn")]
        worst = "fail" if any(c["status"] == "fail" for c in bad) else "warn" if bad else "pass"
        if any(c.get("id") == "CC-8" and c.get("status") == "fail" for c in raw["checks"]):
            return _c("V-08", "fail", "Area integrity (CC-8) failed: a software fault")
        return _c("V-08", worst, "; ".join(f"{c['id']} {c['status']}" for c in bad) or "CC-1 to CC-8 pass")
    if raw.get("aftershock_sequences"):
        return _c("V-08", "warn", "An aftershock sequence follows a large earthquake in the window and raises the rate")
    return _c("V-08", "not_applicable", "No known confounder applies")


CHECKS = {"V-01": v01, "V-02": v02, "V-03": v03, "V-04": v04, "V-06": v06, "V-07": v07, "V-08": v08}


def validate(f: Finding, out: TaskOutput) -> Validity:
    """The checks the capability declares (V-04 always runs on numbers); V-05 runs per answer."""
    ids = sorted(set(out.capability.checks) | {"V-04"})
    checks = [CHECKS[i](f, out) for i in ids if i in CHECKS]
    results = [c.result for c in checks]
    status = "fail" if "fail" in results else "warn" if "warn" in results else "pass" if "pass" in results else "unchecked"
    return Validity(status=status, checks=checks)


def cross_source(findings: list[Finding], tolerance: float = 0.10) -> list[Finding]:
    """V-05: findings of the same title from different capabilities are compared."""
    out = []
    for f in findings:
        peers = [g for g in findings if g is not f and g.title == f.title and g.provenance.capability != f.provenance.capability and isinstance(g.value.magnitude, (int, float))]
        if not peers or not isinstance(f.value.magnitude, (int, float)):
            out.append(f)
            continue
        g = peers[0]
        a, b = float(f.value.magnitude), float(g.value.magnitude)
        rel = abs(a - b) / max(abs(a), abs(b), 1e-12)
        c = Check(id="V-05", result="pass" if rel <= tolerance else "warn", note=f"{g.provenance.capability} gives {g.display.value}" + ("" if rel <= tolerance else "; the sources disagree"))
        checks = [*f.validity.checks, c]
        status = f.validity.status if c.result == "pass" or f.validity.status == "fail" else "warn"
        out.append(f.model_copy(update={"validity": Validity(status=status, checks=checks)}))
    return out


def key_findings(findings: list[Finding]) -> list[Finding]:
    """The most important finding of each ask."""
    best: dict[int, Finding] = {}
    for f in findings:
        if f.ask_index is None or f.kind not in ("quantity", "category"):
            continue
        if f.ask_index not in best or f.importance > best[f.ask_index].importance:
            best[f.ask_index] = f
    return list(best.values())


def grade(findings: list[Finding], explanation: bool = False) -> tuple[str | None, list[str]]:
    """A to D by the rules of p. 56 §19.2, with reasons."""
    if explanation:
        return None, []
    keys = key_findings(findings)
    if not keys:
        return None, ["No key finding to grade"]
    reasons: list[str] = []
    fails = [(f, c) for f in keys for c in f.validity.checks if c.result == "fail"]
    if fails:
        return "D", [f"{f.title}: {c.id} {NAMES.get(c.id, (c.id,))[0]} failed ({c.note})" for f, c in fails]
    warns = [(f, c) for f in keys for c in f.validity.checks if c.result == "warn"]
    norun = [(f, c) for f in keys for c in f.validity.checks if c.result == "could_not_run"]
    unchecked_model = [f for f in keys if f.provenance.tag == "model_prediction" and not any(c.id == "V-05" and c.result == "pass" for c in f.validity.checks)]
    reasons += [f"{f.title}: {c.id} {NAMES[c.id][0]} with a caveat ({c.note})" for f, c in warns]
    reasons += [f"{f.title}: {c.id} could not run" for f, c in norun]
    reasons += [f"{f.title} is a model prediction without an independent check" for f in unchecked_model]
    if len(warns) > 2 or norun or unchecked_model:
        return "C", reasons
    if warns:
        return "B", reasons
    passed = sorted({c.id for f in keys for c in f.validity.checks if c.result == "pass"})
    return "A", [f"Every applicable check passes ({', '.join(passed)})" if passed else "No check raised a concern"]


def honesty_notes(findings: list[Finding]) -> list[str]:
    """Rule 4 and 5 of p. 56 §19.3, as limitations."""
    notes = []
    if any(f.provenance.tag in ("forecast", "model_prediction") for f in findings):
        notes.append(NOT_OFFICIAL)
    for f in findings:
        for c in f.validity.checks:
            if c.id in ("V-05", "V-06", "V-08") and c.result in ("warn", "fail") and c.note:
                formatted = f"{f.title}: {c.note}."
                if formatted not in notes:
                    notes.append(formatted)
    return notes
