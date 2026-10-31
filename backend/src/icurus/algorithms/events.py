"""Event detection in a series (spec p. 43): an event starts when the series exceeds a threshold
for at least d consecutive samples and ends when it falls below; start, peak, end, duration and
peak value are reported."""

from __future__ import annotations

from datetime import datetime

from icurus.algorithms import q, register


def threshold_events(times: list[str], values: list[float | None], threshold: float | list[float], min_samples: int = 1, above: bool = True) -> list[dict]:
    th = threshold if isinstance(threshold, list) else [threshold] * len(values)
    events, run = [], []
    for i, v in enumerate(values):
        hit = v is not None and ((v > th[i]) if above else (v < th[i]))
        if hit:
            run.append(i)
        if (not hit or i == len(values) - 1) and run:
            if len(run) >= min_samples:
                peak = max(run, key=lambda k: values[k] if above else -values[k])
                start, end = datetime.fromisoformat(times[run[0]]), datetime.fromisoformat(times[run[-1]])
                events.append({"start": times[run[0]], "end": times[run[-1]], "peak_time": times[peak], "peak_value": values[peak], "samples": len(run), "duration_s": (end - start).total_seconds()})
            run = []
    return events


@register("algo.threshold_events")
def run_threshold_events(inputs: list[dict], params: dict) -> dict:
    d = inputs[0]
    if "values" in d:
        times, values, unit = d["times"], d["values"], d.get("unit", "1")
    else:
        k = params.get("variable") or next(iter(d["variables"]))
        times, values, unit = d["times"], d["variables"][k]["values"], d["variables"][k]["unit"]
    if "threshold" not in params:
        raise ValueError("threshold events need a threshold")
    ev = threshold_events(times, values, params["threshold"], int(params.get("min_samples", 1)), params.get("above", True))
    return {"kind": "event_list", "events": ev, "quantities": {"event_count": q(len(ev), "count"), "longest_samples": q(max((e["samples"] for e in ev), default=0), "count")}, "threshold": {"value": params["threshold"], "unit": unit, "min_samples": int(params.get("min_samples", 1))}}
