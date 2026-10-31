"""SeisBench PhaseNet (phase picking) and EQTransformer (detection + picking) on Cosmos.

Waveforms are fetched by the worker from FDSN (EarthScope/IRIS by default) or read from a miniSEED reference;
the backend only sends station codes and a time window. Preprocessing per ICU-BE-003 Section 12.2: remove the
mean, merge gaps, resample to 100 Hz, components ordered Z, N, E (1/2 horizontals renamed N/E). Inference is
SeisBench's own ``annotate`` (probability traces) and ``classify_aggregate`` (picks/detections above
per-phase thresholds, default 0.3), so both raw curves and picks come from one pass.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from typing import Any

import numpy as np

from icurus_worker.capabilities import Capability, RawResult, RunContext
from icurus_worker.errors import WorkerError, invalid, unavailable_input
from icurus_worker.io import fetch

log = logging.getLogger("cosmos.seis")

LIMIT = "Picks are arrival-time probabilities; locations and magnitudes need association and station geometry."
REGION_WEIGHTS = {"IV": "instance", "MN": "instance", "CI": "scedc", "AZ": "scedc"}  # by network code
MAX_WINDOW_S = 6 * 3600
MAX_TRACES = 120


class SeisModels:
    """One architecture, several pretrained weight sets, each loaded on first use."""

    def __init__(self, arch: str, device: str):
        self.arch, self.device, self._m = arch, device, {}

    def get(self, weights: str):
        import seisbench.models as sbm
        import torch

        if weights not in self._m:
            cls = getattr(sbm, self.arch)
            try:
                m = cls.from_pretrained(weights, update=True)  # v1 of several weights had wrong normalisation
            except ValueError as exc:
                raise invalid(f"Unknown {self.arch} weights {weights!r}.",
                              {"available": cls.list_pretrained(remote=False)}) from exc
            m.to(torch.device(self.device)).eval()
            self._m[weights] = m
        return self._m[weights]

    def loaded(self) -> list[str]:
        return list(self._m)


def loader(arch: str):
    def _load(device: str, settings) -> SeisModels:
        import seisbench  # noqa: F401

        return SeisModels(arch, device)

    return _load


# ---------- waveforms -------------------------------------------------------------------------------------

def get_stream(ctx: RunContext):
    import obspy
    from obspy import UTCDateTime

    src = ctx.input(0).source
    kind = src.get("type")
    meta: dict[str, Any] = {"source": kind}
    with ctx.timed("io_s"):
        if kind == "fdsn":
            from obspy.clients.fdsn import Client

            t0, t1 = UTCDateTime(src["starttime"]), UTCDateTime(src["endtime"])
            if not 0 < t1 - t0 <= MAX_WINDOW_S:
                raise invalid(f"The time window must be between 0 and {MAX_WINDOW_S // 3600} h.")
            client_name = src.get("client", "EARTHSCOPE")
            try:
                client = Client(client_name, timeout=120)
            except Exception:
                client = Client("IRIS", timeout=120)  # older ObsPy name for EarthScope
            try:
                st = client.get_waveforms(src["network"], src["station"], src.get("location", "*"),
                                          src.get("channel", "HH?,BH?,EH?"), t0, t1)
            except Exception as exc:
                raise unavailable_input(f"FDSN returned no data: {type(exc).__name__}: {str(exc)[:200]}",
                                        {k: src.get(k) for k in ("network", "station", "channel", "starttime", "endtime")})
            meta.update(client=client_name, starttime=str(t0), endtime=str(t1))
        elif kind == "example":
            st = obspy.read()  # ObsPy's bundled 3-component example (BW.RJOB, 100 Hz, 30 s, local event)
            meta["note"] = "ObsPy bundled example stream BW.RJOB 2009-08-24"
        else:
            st = obspy.read(str(fetch(src, ctx.workdir / "in")))
    if len(st) == 0:
        raise unavailable_input("The waveform request returned no traces.")
    return st, meta


def preprocess(st, target_hz: float = 100.0):
    """Mean removal, gap merge, 100 Hz, Z/N/E naming. Returns (stream, used, rejected, noise)."""
    st = st.copy()
    for tr in st:
        c = tr.stats.channel
        if c and c[-1] in "12":
            tr.stats.channel = c[:-1] + ("N" if c[-1] == "1" else "E")
    st.merge(method=1, fill_value="interpolate")
    st.detrend("demean")
    for tr in st:
        if abs(tr.stats.sampling_rate - target_hz) > 1e-6:
            if tr.stats.sampling_rate > target_hz:
                tr.filter("lowpass", freq=0.45 * target_hz, corners=4, zerophase=True)
            tr.interpolate(sampling_rate=target_hz, method="lanczos", a=20)
    groups: dict[str, dict[str, Any]] = defaultdict(dict)
    for tr in st:
        key = f"{tr.stats.network}.{tr.stats.station}.{tr.stats.location}.{tr.stats.channel[:2]}"
        groups[key][tr.stats.channel[-1]] = tr
    used, rejected, noise = [], [], {}
    keep = []
    for key, comps in groups.items():
        if not {"Z", "N", "E"} <= set(comps):
            rejected.append({"station": key, "reason": f"components {''.join(sorted(comps))}, need Z, N and E"})
            continue
        used.append(key)
        for c in "ZNE":
            tr = comps[c]
            keep.append(tr)
            n = max(int(0.05 * tr.stats.npts), 100)
            noise[tr.id] = float(np.std(tr.data[:n]))  # counts, pre-event window
    if len(keep) > MAX_TRACES:
        raise invalid(f"Too many traces ({len(keep)}); narrow the station selection to {MAX_TRACES // 3} stations.")
    from obspy import Stream

    return Stream(keep), used, rejected, noise


def _pad_short(st, in_samples: int) -> list[str]:
    """SeisBench skips traces shorter than the model window; pad them with zeros so they are annotated."""
    short = []
    for tr in st:
        if tr.stats.npts < in_samples:
            short.append(tr.id)
            t0 = tr.stats.starttime
            tr.trim(t0, t0 + (in_samples - 1) / tr.stats.sampling_rate, pad=True, fill_value=0.0)
    return short


def _compact(ann, hz: float = 10.0, max_len: int = 3600) -> dict[str, Any]:
    """Probability curves max-pooled (peaks survive) to at most 10 Hz and at most ``max_len`` values per
    curve, so an hour of three stations stays a few hundred kB of JSON on the tunnel; rounded to 3 decimals."""
    import math

    out = {}
    for tr in ann:
        f = max(1, int(round(tr.stats.sampling_rate / hz)), math.ceil(tr.stats.npts / max_len))
        n = (tr.stats.npts // f) * f
        d = tr.data[:n].reshape(-1, f).max(axis=1) if n else tr.data
        out[tr.id] = {"start": str(tr.stats.starttime), "sampling_hz": tr.stats.sampling_rate / f,
                      "values": np.round(d.astype(float), 3).tolist()}
    return out


def _weights(ctx: RunContext, used: list[str], arch: str) -> tuple[str, str]:
    w = ctx.param("weights")
    if w:
        return w, "requested"
    nets = {u.split(".")[0] for u in used}
    for n in nets:
        if n in REGION_WEIGHTS:
            return REGION_WEIGHTS[n], f"regional default for network {n}"
    return ("stead", "global default (STEAD)") if arch == "PhaseNet" else ("original", "global default (original EQTransformer weights)")


def run(arch: str):
    def _infer(ctx: RunContext) -> RawResult:
        holder: SeisModels = ctx.model
        st, meta = get_stream(ctx)
        ctx.progress(0.2, "preprocessing waveforms")
        st, used, rejected, noise = preprocess(st)
        if not used:
            raise unavailable_input("No station has all three components.", {"rejected": rejected})
        weights, why = _weights(ctx, used, arch)
        model = holder.get(weights)
        span_h = max((max(tr.stats.endtime for tr in st) - min(tr.stats.starttime for tr in st)) / 3600, 1e-6)
        short = _pad_short(st, model.in_samples)
        p_thr, s_thr = float(ctx.param("P_threshold", 0.3)), float(ctx.param("S_threshold", 0.3))
        overlap = int(ctx.param("overlap", model.in_samples // 2))
        args = {"P_threshold": p_thr, "S_threshold": s_thr}
        if arch == "EQTransformer":
            args["detection_threshold"] = float(ctx.param("detection_threshold", 0.3))
        ctx.progress(0.4, f"{arch} ({weights}) on {len(used)} station(s)")
        with ctx.timed("infer_s"):
            ann = model.annotate(st, overlap=overlap, batch_size=int(ctx.param("batch_size", 64)))
            out = model.classify_aggregate(ann, args)
        if len(ann) == 0:
            raise unavailable_input("The model produced no annotation for these traces.", {"traces": len(st)})
        picks = [{"trace_id": p.trace_id, "station": ".".join(p.trace_id.split(".")[:2]), "phase": p.phase,
                  "time": str(p.peak_time), "probability": round(float(p.peak_value), 4),
                  "start": str(p.start_time), "end": str(p.end_time)} for p in out.picks]
        dets = [{"trace_id": d.trace_id, "start": str(d.start_time), "end": str(d.end_time),
                 "probability": round(float(d.peak_value), 4) if d.peak_value is not None else None}
                for d in getattr(out, "detections", [])]
        res = RawResult(model={"id": f"seisbench.{arch}", "weights": weights, "weights_choice": why,
                               "seisbench": __import__("seisbench").__version__,
                               "in_samples": model.in_samples, "sampling_rate": model.sampling_rate})
        res.metric("p_picks", sum(p["phase"] == "P" for p in picks), "1")
        res.metric("s_picks", sum(p["phase"] == "S" for p in picks), "1")
        res.metric("stations_used", len(used), "1").metric("stations_rejected", len(rejected), "1")
        res.metric("window", span_h, "h").metric("picks_per_hour", len(picks) / span_h, "per h")
        if arch == "EQTransformer":
            res.metric("detections", len(dets), "1")
        res.raw = {"picks": picks, "detections": dets, "stations_used": used, "stations_rejected": rejected,
                   "thresholds": args, "overlap_samples": overlap,
                   "probability_traces": _compact(ann) if ctx.param("return_traces", True) else None}
        res.input_stats = {**meta, "traces": len(st), "sampling_hz": 100.0, "noise_std_counts": noise,
                           "start": str(min(tr.stats.starttime for tr in st)),
                           "end": str(max(tr.stats.endtime for tr in st))}
        res.warnings.append(LIMIT)
        if short:
            res.warnings.append(f"{len(short)} trace(s) were shorter than the {model.in_samples}-sample model window and "
                                "were zero-padded at the end; picks in the padding are impossible but edge effects are.")
        return res

    return _infer


def mock(arch: str):
    def _m(ctx):
        r = RawResult(model={"id": f"mock:seisbench.{arch}"}, raw={"mock": True, "picks": []})
        return r.metric("p_picks", 3, "1").metric("s_picks", 2, "1")

    return _m


def selftest(arch: str):
    def st():
        def judge(pub, workdir):
            ph = {p["phase"] for p in pub["raw"]["picks"]}
            want = {"P"} if arch == "PhaseNet" else set()
            det_ok = arch != "EQTransformer" or len(pub["raw"]["detections"]) >= 1
            ok = want <= ph and det_ok and len(pub["raw"]["picks"]) >= 1
            return ok, (f"ObsPy example BW.RJOB (local event): phases {sorted(ph)}, {len(pub['raw']['picks'])} pick(s), "
                        f"{len(pub['raw']['detections'])} detection(s)")

        return {"request": {"inputs": [{"kind": "seismic_waveform_3c", "source": {"type": "example"}}]},
                "judge": judge}

    return st


def check() -> tuple[str, str | None]:
    try:
        import obspy  # noqa: F401
        import seisbench  # noqa: F401
    except Exception as exc:
        return ("missing", f"seisbench/obspy not importable: {exc}")
    return ("ok", None)


def capabilities() -> list[Capability]:
    base = {"consumes": [{"kind": "seismic_waveform_3c", "constraints": {"sampling_hz": 100, "components": "ZNE"}}],
            "frames": ["station"], "licence": "GPL-3.0", "provenance_tag": "model_prediction",
            "validity": {"notes": LIMIT}}
    return [
        Capability(id="model.phasenet.pick", version="1.0.0", model_key="phasenet", load=loader("PhaseNet"),
                   infer=run("PhaseNet"), mock=mock("PhaseNet"), gpu=1, allow_cpu=True, status="implemented",
                   check=check, selftest=selftest("PhaseNet"),
                   descriptor={**base, "operation": "detect", "produces": [{"kind": "phase_picks"}],
                               "measurands": ["phase_arrival_time", "event_count"], "objects": ["earthquake"],
                               "skill": {"metric": "pick F1", "value": None, "source": "SeisBench benchmark"},
                               "cost": {"gpu_seconds": 5, "llm_tokens": 0, "data_mb": 20},
                               "latency_s": {"p50": 20, "p95": 90}},
                   model_card={"package": "seisbench", "weights": "stead|instance|scedc|ethz|geofon|neic|original|..."}),
        Capability(id="model.eqtransformer.detect", version="1.0.0", model_key="eqtransformer",
                   load=loader("EQTransformer"), infer=run("EQTransformer"), mock=mock("EQTransformer"), gpu=1,
                   allow_cpu=True, status="implemented", check=check, selftest=selftest("EQTransformer"),
                   descriptor={**base, "operation": "detect", "produces": [{"kind": "event_catalogue"}],
                               "measurands": ["event_count", "phase_arrival_time"], "objects": ["earthquake"],
                               "skill": {"metric": "detection F1", "value": None, "source": "SeisBench benchmark"},
                               "cost": {"gpu_seconds": 8, "llm_tokens": 0, "data_mb": 20},
                               "latency_s": {"p50": 30, "p95": 120}},
                   model_card={"package": "seisbench", "weights": "original|stead|instance|scedc|..."}),
    ]


__all__ = ["capabilities", "WorkerError"]
