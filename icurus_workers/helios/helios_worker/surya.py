"""Surya-1.0 on Helios: one-hour-ahead SDO forecast with autoregressive rollout, and the official NASA flare
head (probability of a flare of class M1.0 or above in the next 24 hours).

The forecast path drives the functions of the Surya repository's ``easy_inference/run_easy_inference.py``
(dataset, signum-log transform, rollout, inverse transform, NetCDF writer) with the model kept loaded between
tasks instead of rebuilt per run. The flare path loads ``solar_flare_weights.pth`` with the repo's own
``downstream_examples/solar_flare_forcasting/infer.load_model``. Inputs are read from the public Surya Bench
bucket (13 May 2010 to 31 July 2024, hourly files ``YYYY/MM/YYYYMMDD_HHMM.nc``).
"""

from __future__ import annotations

import importlib
import importlib.util
import logging
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

from icurus_worker import hub
from icurus_worker.capabilities import Capability, LocalArtifact, RawResult, RunContext
from icurus_worker.errors import WorkerError, invalid, unavailable_input
from icurus_worker.io import download, fetch_hf, s3_public_url

log = logging.getLogger("helios.surya")

FM_REPO = "nasa-ibm-ai4science/Surya-1.0"
FLARE_REPO = "nasa-ibm-ai4science/solar_flares_surya"
FLARE_LABELS = "nasa-ibm-ai4science/surya-bench-flare-forecasting"
BUCKET = "nasa-surya-bench"
ARCHIVE = (datetime(2010, 5, 13, tzinfo=timezone.utc), datetime(2024, 7, 31, 23, 0, tzinfo=timezone.utc))
CHANNELS = ["aia94", "aia131", "aia171", "aia193", "aia211", "aia304", "aia335", "aia1600",
            "hmi_m", "hmi_bx", "hmi_by", "hmi_bz", "hmi_v"]
UNITS = {**{c: "DN/s" for c in CHANNELS if c.startswith("aia")}, "hmi_m": "G", "hmi_bx": "G", "hmi_by": "G",
         "hmi_bz": "G", "hmi_v": "m/s"}
NOT_OFFICIAL = "Research forecast from Surya; not an official space-weather warning (see NOAA SWPC)."


def repo_dir() -> Path:
    return Path(os.environ.get("SURYA_REPO", "/kaggle/working/Surya"))


def _ensure_paths() -> None:
    root = repo_dir()
    if not (root / "surya").exists():
        raise WorkerError("model_not_loaded", f"Surya repository not found at {root}; clone it (see notebook).")
    for p in (root, root / "easy_inference"):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))


def easy():
    """The repo's run_easy_inference module, imported once under a unique name."""
    _ensure_paths()
    name = "surya_easy_inference"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, repo_dir() / "easy_inference" / "run_easy_inference.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def scratch(settings) -> Path:
    base = Path("/kaggle/tmp") if Path("/kaggle/tmp").exists() else Path(settings.root)
    d = base / "surya-bench"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---------- archive access --------------------------------------------------------------------------------

def parse_time(ctx: RunContext) -> tuple[datetime, list[str]]:
    src = ctx.input(0).source
    raw = src.get("time") if src.get("type") == "time" else ctx.param("time")
    if not raw:
        raise invalid("Give the reference time as an input {'kind': 'solar_image_cube', 'source': "
                      "{'type': 'time', 'time': 'YYYY-MM-DDTHH:MM:SSZ'}}.")
    t = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    t = t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    notes = []
    rounded = (t + timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)
    if rounded != t:
        notes.append(f"Reference time rounded to the hourly archive cadence: {rounded:%Y-%m-%d %H:%M} UTC.")
    if not (ARCHIVE[0] + timedelta(hours=1) <= rounded <= ARCHIVE[1]):
        raise invalid("Surya inputs exist only inside the Surya Bench archive (13 May 2010 to 31 July 2024).",
                      {"requested": rounded.isoformat()})
    return rounded, notes


def frame(t: datetime, settings, ctx: RunContext, required: bool = True) -> Path | None:
    key = f"{t:%Y}/{t:%m}/{t:%Y%m%d_%H%M}.nc"
    try:
        with ctx.timed("io_s"):
            return download(s3_public_url(BUCKET, key), scratch(settings) / f"{t:%Y%m}", f"{t:%Y%m%d_%H%M}.nc",
                            timeout=900)
    except WorkerError:
        if required:
            raise unavailable_input(f"Surya Bench has no file for {t:%Y-%m-%d %H:%M} UTC.", {"key": key})
        return None


def prune_cache(settings, keep: int = 40) -> None:
    files = sorted(scratch(settings).rglob("*.nc"), key=lambda p: p.stat().st_atime)
    for p in files[:-keep]:
        p.unlink(missing_ok=True)


def write_index(path: Path, times: list[datetime], files: dict[datetime, Path | None]) -> Path:
    import pandas as pd

    rows = [{"path": str(files[t]) if files.get(t) else "", "timestep": t.strftime("%Y-%m-%d %H:%M:%S"),
             "present": 1 if files.get(t) else 0} for t in times]
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


# ---------- models ----------------------------------------------------------------------------------------

class SuryaFM:
    def __init__(self, model, base_config, scalers, device, amp, info):
        self.model, self.base_config, self.scalers, self.device, self.amp, self.info = (
            model, base_config, scalers, device, amp, info)


def load_forecast(device: str, settings) -> SuryaFM:
    import torch
    import yaml

    rei = easy()
    cfg = hub.model_file(FM_REPO, "config.yaml", settings.models_dir)
    sc = hub.model_file(FM_REPO, "scalers.yaml", settings.models_dir)
    w = hub.model_file(FM_REPO, "surya.366m.v1.pt", settings.models_dir)
    base = yaml.safe_load(cfg.read_text())
    base["data"]["time_delta_input_minutes"] = [-60, 0]  # as easy_inference/config_easy.yaml
    base["data"]["time_delta_target_minutes"] = 60
    base["data"]["n_input_timestamps"] = 2
    scalers = rei.build_scalers(info=yaml.safe_load(sc.read_text()))
    model = rei.build_model(base)
    model.load_state_dict(torch.load(w, map_location="cpu", weights_only=True), strict=True)
    dev = torch.device(device)
    model.to(dev).eval()
    dtype_type = dev.type
    amp = rei.resolve_dtype("auto", dtype_type)
    if os.environ.get("SURYA_COMPILE") == "1" and dtype_type == "cuda":
        model = torch.compile(model, mode="reduce-overhead")
    return SuryaFM(model, base, scalers, dev, amp, hub.model_info(FM_REPO, w, {"amp_dtype": str(amp)}))


class SuryaFlare:
    def __init__(self, model, config, scalers, device, amp, labels, info):
        self.model, self.config, self.scalers, self.device, self.amp, self.labels, self.info = (
            model, config, scalers, device, amp, labels, info)


def _flare_module():
    _ensure_paths()
    d = repo_dir() / "downstream_examples" / "solar_flare_forcasting"
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))
    return importlib.import_module("infer")


def _load_labels() -> Any:
    import pandas as pd

    frames = []
    for name in ("train.csv", "validation.csv", "leaky_validation.csv", "test.csv"):
        try:
            p = fetch_hf(FLARE_LABELS, name, repo_type="dataset")
        except Exception:
            continue
        df = pd.read_csv(p)
        df["split"] = name.removesuffix(".csv")
        frames.append(df)
    if not frames:
        return None
    df = pd.concat(frames, ignore_index=True)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    return df.set_index("timestamp").sort_index()


def load_flare(device: str, settings) -> SuryaFlare:
    import torch
    import yaml

    rei = easy()
    infer_mod = _flare_module()
    d = repo_dir() / "downstream_examples" / "solar_flare_forcasting"
    config = yaml.safe_load((d / "config_infer.yaml").read_text())
    sc = hub.model_file(FM_REPO, "scalers.yaml", settings.models_dir)
    w_fm = hub.model_file(FM_REPO, "surya.366m.v1.pt", settings.models_dir)
    w = hub.model_file(FLARE_REPO, "solar_flare_weights.pth", settings.models_dir)
    config["data"]["scalers"] = yaml.safe_load(sc.read_text())
    config["dtype"] = torch.float32  # as infer.main converts the YAML string; autocast is applied at run time
    config["pretrained_path"] = str(w_fm)  # get_model requires it; the flare checkpoint then overrides all weights
    dev = torch.device(device)
    model = infer_mod.load_model(config, str(w), dev)
    model.eval()
    scalers = rei.build_scalers(info=config["data"]["scalers"])
    labels = _load_labels()
    return SuryaFlare(model, config, scalers, dev, rei.resolve_dtype("auto", dev.type), labels,
                      hub.model_info(FLARE_REPO, w, {"label": "max GOES class >= M1.0 within the next 24 h",
                                                     "backbone": FM_REPO}))


# ---------- inference -------------------------------------------------------------------------------------

def _block(a: np.ndarray, size: int) -> np.ndarray:
    f = max(1, a.shape[-1] // size)
    if f == 1:
        return a
    h, w = (a.shape[-2] // f) * f, (a.shape[-1] // f) * f
    a = a[..., :h, :w]
    return np.nanmean(a.reshape(*a.shape[:-2], h // f, f, w // f, f), axis=(-3, -1))


def infer_forecast(ctx: RunContext) -> RawResult:
    import h5netcdf
    import torch

    m: SuryaFM = ctx.model
    rei = easy()
    t, notes = parse_time(ctx)
    rollout = int(ctx.param("rollout_steps", 0))
    if not 0 <= rollout <= 11:
        raise invalid("rollout_steps must be 0..11 (1 to 12 hours ahead).")
    steps = rollout + 1
    want = [c for c in ctx.param("channels_out", ["aia94", "aia171", "aia193", "aia304", "hmi_m"]) if c in CHANNELS]
    preview = int(ctx.param("preview_size", 1024))

    ctx.progress(0.02, "fetching SDO inputs from Surya Bench")
    times = [t - timedelta(hours=1), t] + [t + timedelta(hours=k) for k in range(1, steps + 1)]
    files = {tt: frame(tt, ctx.settings, ctx, required=tt <= t) for tt in times}
    index = write_index(ctx.workdir / "index.csv", times, files)
    context = {"base_config": m.base_config, "scalers": m.scalers, "model": m.model, "device": m.device,
               "device_type": m.device.type, "amp_dtype": m.amp,
               "autocast_enabled": rei.supports_autocast(m.device.type, m.amp), "index_path": index,
               "prediction_steps": steps}
    advanced = {"num_workers": 0, "prefetch_factor": 2, "prediction_dtype": "float16", "gt_prefetch_workers": 2}
    ctx.progress(0.15, "preparing inputs")
    data = rei._prepare_inference_data(advanced, context, show_progress=False)
    batch_data, batch_meta = next(iter(data["dataloader"]))
    ref = np.datetime64(batch_meta["timestamps_input"][0][-1], "s")
    if ref != np.datetime64(t.replace(tzinfo=None), "s"):
        raise WorkerError("internal", "Surya dataset picked a different reference time.", {"got": str(ref)})
    nc_path = ctx.workdir / "prediction.nc"
    io = rei._init_single_sample_io(batch_data, batch_meta, nc_path, data["channels"], steps, data["np_dtype"],
                                    data["target_delta_minutes"], data["expected_img_size"], False)
    ctx.progress(0.3, "running Surya")
    pool = ThreadPoolExecutor(max_workers=max(2, steps))
    futures = [pool.submit(data["load_gt_frame_for_prediction_timestamp"], io["prediction_timestamps"][i])
               for i in range(steps)]
    if m.device.type == "cuda":
        torch.cuda.reset_peak_memory_stats(m.device)
    try:
        with ctx.timed("infer_s"):
            ts = batch_data["ts"].to(m.device)
            td = batch_data["time_delta_input"].to(m.device)
            rei._run_single_sample_rollout(
                model=m.model, ts=ts, time_delta_input=td, writer=io["writer"], sample_id=io["sample_id"],
                channels=data["channels"], prediction_steps=steps, input_labels=io["input_labels"],
                output_labels=io["output_labels"], prediction_timestamps=io["prediction_timestamps"],
                inverse_batch_fn=data["inverse_batch_fn"],
                load_gt_frame_for_prediction_timestamp=data["load_gt_frame_for_prediction_timestamp"],
                prediction_dtype=data["np_dtype"], nan_frame_hw=io["nan_frame_hw"], device=m.device,
                device_type=m.device.type, amp_dtype=m.amp, autocast_enabled=context["autocast_enabled"],
                gt_prefetch_workers=2, show_progress=False, skip_gt=False,
                inverse_batch_fn_gpu=data["inverse_batch_fn_gpu"], pre_gt_futures=futures, gt_executor=pool)
            peak = torch.cuda.max_memory_allocated(m.device) / 2**20 if m.device.type == "cuda" else None
    finally:
        pool.shutdown(wait=True)
        io["writer"].finalize(samples_written=1)
        del batch_data
    ctx.progress(0.8, "scoring the forecast against the observed Sun and persistence")
    last = rei._read_channels_frame(files[t], data["channels"]).astype(np.float32)  # physical, time t
    res = RawResult(model=m.info)
    per_channel: dict[str, Any] = {}
    pred_ts = [str(x) for x in np.asarray(io["prediction_timestamps"]).astype("datetime64[m]")]
    with h5netcdf.File(nc_path, "r") as nc:
        for ci, ch in enumerate(data["channels"]):
            rows = []
            for k in range(steps):
                p = np.asarray(nc.variables[ch][0, k], np.float32)
                g = np.asarray(nc.variables[f"gt_{ch}"][0, k], np.float32)
                if np.isfinite(g).any():
                    ok = np.isfinite(g) & np.isfinite(p) & np.isfinite(last[ci])
                    rmse = float(np.sqrt(np.mean((p[ok] - g[ok]) ** 2)))
                    pers = float(np.sqrt(np.mean((last[ci][ok] - g[ok]) ** 2)))
                    rows.append({"lead_h": k + 1, "time": pred_ts[k], "rmse": rmse, "mae": float(np.mean(np.abs(p[ok] - g[ok]))),
                                 "rmse_persistence": pers, "skill_vs_persistence": (1 - rmse / pers) if pers > 0 else None,
                                 "observed_mean": float(np.mean(g[ok])), "forecast_mean": float(np.mean(p[ok]))})
                else:
                    rows.append({"lead_h": k + 1, "time": pred_ts[k], "rmse": None, "observed": False,
                                 "forecast_mean": float(np.nanmean(p))})
            per_channel[ch] = {"unit": UNITS[ch], "steps": rows}
            first = rows[0]
            if first.get("rmse") is not None:
                res.metric(f"rmse_{ch}_1h", first["rmse"], UNITS[ch])
                res.metric(f"skill_vs_persistence_{ch}_1h", first["skill_vs_persistence"], "1")
            if ch in want:
                fc = np.stack([_block(np.asarray(nc.variables[ch][0, k], np.float32), preview) for k in range(steps)])
                ob = np.stack([_block(np.asarray(nc.variables[f"gt_{ch}"][0, k], np.float32), preview) for k in range(steps)])
                out = ctx.workdir / f"forecast_{ch}.npz"
                np.savez_compressed(out, forecast=fc.astype(np.float16), observed=ob.astype(np.float16),
                                    error=(fc - ob).astype(np.float16), lead_hours=np.arange(1, steps + 1),
                                    times=np.array(pred_ts), unit=UNITS[ch])
                res.artifacts.append(LocalArtifact(f"forecast_{ch}", out, "application/x-npz"))
    observed_steps = sum(1 for r in per_channel[CHANNELS[2]]["steps"] if r.get("rmse") is not None)
    res.metric("lead_time", steps, "h").metric("observed_steps", observed_steps, "1")
    if peak is not None:
        res.metric("gpu_peak_memory", peak, "MiB")
    res.raw = {"channels": per_channel, "input_times": [f"{t - timedelta(hours=1):%Y-%m-%dT%H:%MZ}", f"{t:%Y-%m-%dT%H:%MZ}"],
               "prediction_times": pred_ts, "resolution_px": int(m.base_config["model"]["img_size"]),
               "preview_px": preview, "amp_dtype": str(m.amp)}
    res.input_stats = {"files": {str(k.isoformat()): (v.name if v else None) for k, v in files.items()},
                       "channel_means_t0": {ch: float(np.nanmean(last[i])) for i, ch in enumerate(data["channels"])}}
    res.warnings += notes + [NOT_OFFICIAL]
    if observed_steps < steps:
        res.warnings.append("Some forecast hours have no observed frame in the archive; they are not scored.")
    keep_nc = any(o.name == "prediction_nc" and o.put_url for o in ctx.outputs)
    if keep_nc or ctx.param("keep_prediction_nc", False):
        res.artifacts.append(LocalArtifact("prediction_nc", nc_path, "application/x-netcdf"))
    else:
        nc_path.unlink(missing_ok=True)  # 0.9 GB per step at full resolution
    prune_cache(ctx.settings)
    return res


def infer_flare(ctx: RunContext) -> RawResult:
    import pandas as pd
    import torch

    m: SuryaFlare = ctx.model
    rei = easy()
    t, notes = parse_time(ctx)
    ctx.progress(0.05, "fetching SDO inputs from Surya Bench")
    files = {tt: frame(tt, ctx.settings, ctx) for tt in (t - timedelta(hours=1), t)}
    index = write_index(ctx.workdir / "index.csv", list(files), files)
    present = pd.read_csv(index)
    present["timestep"] = pd.to_datetime(present["timestep"])
    present = present.set_index("timestep")
    ds = rei.InputOnlyRolloutDataset(present_index=present, reference_timestamps=[pd.Timestamp(t.replace(tzinfo=None))],
                                     channels=m.config["data"]["channels"], time_delta_input_minutes=[-60, 0],
                                     time_delta_target_minutes=60, prediction_steps=1, scalers=m.scalers,
                                     pooling=int(m.config["data"].get("pooling", 1)))
    batch, _ = ds[0]
    feed = {k: torch.as_tensor(v)[None].to(m.device) for k, v in batch.items()}
    ctx.progress(0.4, "running the flare head")
    with ctx.timed("infer_s"), torch.no_grad():
        if m.device.type == "cuda":
            with torch.autocast(device_type="cuda", dtype=m.amp):
                logit = m.model(feed)
        else:
            logit = m.model(feed)
        prob = float(torch.sigmoid(logit.float()).reshape(-1)[0])
    res = RawResult(model=m.info)
    res.metric("flare_probability_m_or_above_24h", prob, "1")
    observed = None
    if m.labels is not None:
        key = pd.Timestamp(t)
        if key in m.labels.index:
            row = m.labels.loc[key]
            row = row.iloc[0] if isinstance(row, pd.DataFrame) else row
            cls = row.get("max_goes_class", row.get("goes_class"))
            observed = {"max_goes_class_24h": None if pd.isna(cls) else str(cls), "label_m_or_above": int(row["label_max"]),
                        "cumulative_index": float(row["cumulative_index"]) if "cumulative_index" in row else None,
                        "split": row["split"], "source": f"{FLARE_LABELS} (GOES XRS)"}
            res.metric("observed_m_or_above_24h", int(row["label_max"]), "1")
            if row["split"] in ("train", "leaky_validation"):
                notes.append(f"{t:%Y-%m-%d %H:%M} lies in the head's training split; this is not an "
                             "out-of-sample test.")
    res.raw = {"probability": prob, "event": "flare of class M1.0 or above (GOES XRS 1-8 A) within 24 h after t",
               "reference_time": f"{t:%Y-%m-%dT%H:%MZ}", "observed": observed,
               "decision_at_0.5": int(prob >= 0.5)}
    res.input_stats = {"files": [p.name for p in files.values()]}
    res.warnings += notes + [NOT_OFFICIAL, "C-class and X-class heads (DMLAB-GSU/Surya-Flare, GPL-3.0) are not "
                                           "integrated; only the >= M1.0 head is served."]
    return res


# ---------- mock, self-tests, registration ---------------------------------------------------------------

def mock_forecast(ctx: RunContext) -> RawResult:
    r = RawResult(model={"id": f"mock:{FM_REPO}"})
    r.metric("rmse_aia171_1h", 42.0, "DN/s").metric("skill_vs_persistence_aia171_1h", 0.1, "1")
    r.raw = {"mock": True}
    return r


def mock_flare(ctx: RunContext) -> RawResult:
    return RawResult(model={"id": f"mock:{FLARE_REPO}"}, raw={"mock": True}).metric(
        "flare_probability_m_or_above_24h", 0.5, "1")


def st_forecast():
    def judge(pub, workdir):
        ch = pub["raw"]["channels"]
        ratios = [c["steps"][0]["rmse"] / c["steps"][0]["rmse_persistence"] for c in ch.values()
                  if c["steps"][0].get("rmse") and c["steps"][0].get("rmse_persistence")]
        med = float(np.median(ratios)) if ratios else float("nan")
        ok = bool(ratios) and np.isfinite(med) and med < 1.5
        return ok, (f"13-channel 1 h forecast for 2014-01-07 16:00 UTC; median RMSE/persistence = {med:.2f} "
                    "(< 1 beats persistence); pass if finite and < 1.5")

    return {"request": {"inputs": [{"kind": "solar_image_cube", "source": {"type": "time",
                                                                          "time": "2014-01-07T16:00:00Z"}}],
                        "params": {"rollout_steps": 0, "channels_out": ["aia171"]}},
            "judge": judge, "deadline_s": 1800}


def st_flare():
    def judge(pub, workdir):
        p = pub["raw"]["probability"]
        obs = (pub["raw"].get("observed") or {}).get("max_goes_class_24h")
        return p >= 0.5, (f"P(>= M1 in 24 h) = {p:.2f} at 2024-05-10 06:00 UTC (AR 13664; observed max class "
                          f"{obs}; test split, out of sample); pass if >= 0.5")

    return {"request": {"inputs": [{"kind": "solar_image_cube", "source": {"type": "time",
                                                                          "time": "2024-05-10T06:00:00Z"}}]},
            "judge": judge, "deadline_s": 1200}


def check() -> tuple[str, str | None]:
    if not (repo_dir() / "surya").exists():
        return ("missing", f"Surya repository not cloned at {repo_dir()}")
    for mod in ("h5netcdf", "skimage", "einops", "peft"):
        if importlib.util.find_spec(mod) is None:
            return ("missing", f"Python package {mod} is not installed")
    try:
        import torch

        if not torch.cuda.is_available():
            return ("missing", "Surya needs a GPU (4096 px inputs); none is available")
    except ImportError:
        return ("missing", "torch is not installed")
    return ("ok", None)


def capabilities() -> list[Capability]:
    common = {"consumes": [{"kind": "solar_image_cube", "constraints": {
        "channels": CHANNELS, "resolution_px": 4096, "archive": "nasa-surya-bench 2010-05-13/2024-07-31"}}],
        "frames": ["heliographic"], "provenance_tag": "model_prediction", "licence": "Apache-2.0"}
    return [
        Capability(
            id="model.surya.forecast_1h", version="1.0.0", model_key="surya-fm", load=load_forecast,
            infer=infer_forecast, mock=mock_forecast, gpu=0, allow_cpu=False, status="experimental", check=check,
            selftest=st_forecast,
            descriptor={**common, "operation": "forecast", "produces": [{"kind": "solar_image_cube"}],
                        "measurands": ["solar_image"], "objects": ["sun"],
                        "validity": {"temporal": "2010-05-14/2024-07-31",
                                     "notes": "One hour ahead per step, up to 12 h by rollout. " + NOT_OFFICIAL},
                        "skill": {"metric": "RMSE vs persistence", "value": None, "source": "per task"},
                        "cost": {"gpu_seconds": 60, "llm_tokens": 0, "data_mb": 1500},
                        "latency_s": {"p50": 180, "p95": 600}},
            model_card={"repo": FM_REPO, "code": "github.com/NASA-IMPACT/Surya easy_inference"}),
        Capability(
            id="model.surya.flare_probability", version="1.0.0", model_key="surya-flare", load=load_flare,
            infer=infer_flare, mock=mock_flare, gpu=1, allow_cpu=False, status="experimental", check=check,
            selftest=st_flare,
            descriptor={**common, "operation": "forecast", "produces": [{"kind": "probability"}],
                        "measurands": ["flare_probability"], "objects": ["solar_flare"],
                        "validity": {"temporal": "2010-05-14/2024-07-31",
                                     "notes": "P(flare >= M1.0 within 24 h). Trained 2010-2019 (Feb 15 to Dec 31); "
                                              "2020-2024 is the out-of-sample test period. " + NOT_OFFICIAL},
                        "skill": {"metric": "TSS", "value": None, "source": "not published on the model card"},
                        "cost": {"gpu_seconds": 30, "llm_tokens": 0, "data_mb": 1000},
                        "latency_s": {"p50": 120, "p95": 400}},
            model_card={"repo": FLARE_REPO, "labels": FLARE_LABELS}),
        Capability(id="model.surya.ar_segmentation", version="0.0.0", model_key=None, load=None, infer=None,
                   mock=mock_flare, status="planned",
                   descriptor={**common, "operation": "segment", "validity": {
                       "notes": "Published head nasa-ibm-ai4science/ar_segmentation_surya exists; adapter not written."}}),
        Capability(id="model.surya.solar_wind", version="0.0.0", model_key=None, load=None, infer=None,
                   mock=mock_flare, status="planned",
                   descriptor={**common, "operation": "forecast", "validity": {
                       "notes": "Published head nasa-ibm-ai4science/solar_wind_surya exists; adapter not written."}}),
    ]
