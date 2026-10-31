"""Prithvi-EO-2.0-300M task heads on Terra: flood (Sen1Floods11, TL variant) and burn scars.

Loading, normalisation and the forward call follow each Hugging Face repo's own ``inference.py``:
``LightningInferenceModel.from_config(config, checkpoint)``, reflectance scaled to 0..1, then
``datamodule.test_transform`` + ``datamodule.aug`` (the head's training normalisation), 512 px windows,
``model(x, temporal_coords=..., location_coords=...).output``. ICURUS adds overlapping windows (64 px,
softmax averaged) as specified in ICU-BE-003 Section 12.1, AOI clipping, true-area accounting and COG output.
"""

from __future__ import annotations

import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from icurus_worker import hub
from icurus_worker.capabilities import Capability, LocalArtifact, RawResult, RunContext
from icurus_worker.errors import WorkerError, invalid
from icurus_worker.gpu import autocast_dtype
from icurus_worker.io import fetch

from . import raster

log = logging.getLogger("terra.prithvi")

HEADS: dict[str, dict[str, Any]] = {
    "flood": {
        "repo": "ibm-nasa-geospatial/Prithvi-EO-2.0-300M-TL-Sen1Floods11",
        "ckpt": "Prithvi-EO-V2-300M-TL-Sen1Floods11.pt",
        "config": "config.yaml",
        "classes": ["no_water", "water"],
        "measurand": "water_area",
        "example": "examples/India_900498_S2Hand.tif",
        "training": "Sen1Floods11: 446 hand-labelled 512x512 Sentinel-2 L1C chips, 11 flood events, 6 continents",
        # Sen1Floods11NonGeoDataModule MEANS/STDS (reflectance) for the six bands, for the input check
        "train_means": [0.1412956, 0.13795798, 0.12353792, 0.30902815, 0.2044958, 0.11912015],
        "train_stds": [0.07406382, 0.07370365, 0.08692279, 0.11798815, 0.09772074, 0.07659938],
    },
    "burn": {
        "repo": "ibm-nasa-geospatial/Prithvi-EO-2.0-300M-BurnScars",
        "ckpt": "Prithvi_EO_V2_300M_BurnScars.pt",
        "config": "burn_scars_config.yaml",
        "classes": ["unburned", "burn_scar"],
        "measurand": "burn_scar_area",
        "example": "examples/subsetted_512x512_HLS.S30.T10SEH.2018190.v1.4_merged.tif",
        "training": "HLS burn scars: ~800 512x512 chips over the contiguous United States, 2018-2021",
        "train_means": None,
        "train_stds": None,
    },
}
IMG = 512


class PrithviHead:
    def __init__(self, head: str, lightning_model: Any, cfg: dict[str, Any], info: dict[str, Any], device: str):
        self.head = head
        self.lm = lightning_model
        self.model = lightning_model.model
        self.datamodule = lightning_model.datamodule
        self.cfg = cfg
        self.info = info
        self.device = device
        margs = (cfg.get("model") or {}).get("init_args", {}).get("model_args", {}) or {}
        dargs = (cfg.get("data") or {}).get("init_args", {}) or {}
        self.temporal = str(margs.get("backbone", "")).endswith("_tl")
        self.bands = dargs.get("bands") or margs.get("backbone_bands")
        # used only if the datamodule exposes no normalisation step (see _normalise)
        self.means, self.stds = dargs.get("means"), dargs.get("stds")


def _patched_config(src: Path, dst: Path) -> Path:
    """The weights come from the fine-tuned checkpoint, so the pretrained backbone need not be downloaded
    again (saves 1.2 GB); everything else is the published config unchanged."""
    cfg = yaml.safe_load(src.read_text())
    ma = cfg.get("model", {}).get("init_args", {}).get("model_args", {})
    if ma.get("backbone_pretrained"):
        ma["backbone_pretrained"] = False
    dst.write_text(yaml.safe_dump(cfg, sort_keys=False))
    return dst


def load(head: str):
    def _load(device: str, settings) -> PrithviHead:
        import torch
        from terratorch.cli_tools import LightningInferenceModel

        spec = HEADS[head]
        ckpt = hub.model_file(spec["repo"], spec["ckpt"], settings.models_dir)
        cfg_path = hub.model_file(spec["repo"], spec["config"], settings.models_dir)
        try:
            hub.model_file(spec["repo"], spec["example"], settings.models_dir)  # for the self-test
        except Exception:  # the example is optional
            pass
        patched = _patched_config(cfg_path, cfg_path.with_name(cfg_path.stem + ".icurus.yaml"))
        argv, sys.argv = sys.argv, sys.argv[:1]  # LightningCLI must not see Jupyter's "-f kernel.json"
        try:
            try:
                lm = LightningInferenceModel.from_config(str(patched), str(ckpt))
            except Exception:
                log.warning("patched config failed to load, retrying with the published config", exc_info=True)
                lm = LightningInferenceModel.from_config(str(cfg_path), str(ckpt))
        finally:
            sys.argv = argv
        lm.model.eval()
        lm.model.to(torch.device(device))
        cfg = yaml.safe_load(cfg_path.read_text())
        info = hub.model_info(spec["repo"], ckpt, {"config": spec["config"]})
        return PrithviHead(head, lm, cfg, info, device)

    return _load


def _windows(h: int, w: int, size: int, overlap: int) -> list[tuple[int, int]]:
    stride = size - overlap
    ys = list(range(0, max(h - size, 0) + 1, stride)) or [0]
    xs = list(range(0, max(w - size, 0) + 1, stride)) or [0]
    if ys[-1] + size < h:
        ys.append(h - size)
    if xs[-1] + size < w:
        xs.append(w - size)
    return [(y, x) for y in ys for x in xs]


def _normalise(dm, chw: np.ndarray, means=None, stds=None):
    """Exactly the repo's inference.py: albumentations test_transform on HWC, then datamodule.aug. If a
    datamodule has no ``aug`` (normalisation) step, the config's means/stds are applied instead."""
    import torch

    if getattr(dm, "aug", None) is None:
        if means is None or stds is None:
            raise WorkerError("internal", "The head's datamodule exposes no normalisation and the config has no means/stds.")
        x = (chw - np.asarray(means, np.float32)[:, None, None]) / np.asarray(stds, np.float32)[:, None, None]
        return torch.from_numpy(x[None].astype(np.float32))
    x = dm.test_transform(image=chw.transpose(1, 2, 0)) if getattr(dm, "test_transform", None) else \
        {"image": torch.from_numpy(chw.copy())}
    x = dm.aug(x)["image"]
    if not torch.is_tensor(x):
        x = torch.as_tensor(x)
    while x.dim() < 4:
        x = x.unsqueeze(0)
    return x.float()


def segment(m: PrithviHead, data: np.ndarray, temporal: list | None, location: list | None, overlap: int, ctx) -> np.ndarray:
    """Positive-class probability for the whole stack, from overlapping 512 px windows."""
    import torch

    _, h, w = data.shape
    ph, pw = max(0, IMG - h), max(0, IMG - w)
    if ph or pw:
        data = np.pad(data, ((0, 0), (0, ph), (0, pw)), mode="reflect")
    H, W = data.shape[1:]
    acc = np.zeros((H, W), np.float32)
    weight = np.zeros((H, W), np.float32)
    # windows blend with a taper so seams do not show; the centre of each window dominates
    ramp = np.minimum(np.arange(IMG) + 1, IMG - np.arange(IMG)).astype(np.float32)
    taper = np.minimum.outer(ramp, ramp)
    taper = np.minimum(taper / max(overlap, 1), 1.0) if overlap else np.ones_like(taper)
    dev = torch.device(m.device)
    tc = torch.tensor([temporal], dtype=torch.float32, device=dev) if (temporal and m.temporal) else None
    lc = torch.tensor([location], dtype=torch.float32, device=dev) if (location and m.temporal) else None
    amp = autocast_dtype(m.device)
    wins = _windows(H, W, IMG, overlap)
    for i, (y, x) in enumerate(wins):
        ctx.progress(0.35 + 0.55 * i / len(wins), f"window {i + 1}/{len(wins)}")
        tile = data[:, y:y + IMG, x:x + IMG]
        xt = _normalise(m.datamodule, tile, m.means, m.stds).to(dev)
        with torch.no_grad():
            if amp is not None:
                with torch.autocast(device_type="cuda", dtype=amp):
                    out = m.model(xt, temporal_coords=tc, location_coords=lc)
            else:
                out = m.model(xt, temporal_coords=tc, location_coords=lc)
            logits = getattr(out, "output", out).float()
            prob = torch.softmax(logits, dim=1)[0, 1].cpu().numpy()
        acc[y:y + IMG, x:x + IMG] += prob * taper
        weight[y:y + IMG, x:x + IMG] += taper
    return (acc / np.maximum(weight, 1e-6))[:h, :w]


def _read_input(ctx: RunContext) -> raster.Stack:
    inp = ctx.input(0)
    src = inp.source
    if src.get("type") == "stac":
        return raster.read_stac(src, inp.aoi, ctx)
    with ctx.timed("io_s"):
        path = fetch(src, ctx.workdir / "in")
    return raster.read_file(path, ctx.param("band_indices"), inp.aoi, ctx.param("scale"))


def _coords(stack: raster.Stack, aoi: dict | None) -> tuple[list | None, list | None]:
    dt = stack.meta.get("datetime")
    temporal = None
    if dt:
        d = datetime.fromisoformat(str(dt).replace("Z", "+00:00"))
        temporal = [[float(d.year), float(d.timetuple().tm_yday)]]
    location = None
    if aoi is not None:
        location = list(raster.centroid_lonlat(aoi))  # [lon, lat]: inference.py passes rasterio's src.lnglat()
    elif stack.crs is not None:
        from rasterio.warp import transform as tr

        h, w = stack.valid.shape
        cx, cy = stack.transform * (w / 2, h / 2)
        lon, lat = tr(stack.crs, "EPSG:4326", [cx], [cy])
        location = [lon[0], lat[0]]
    return temporal, location


def infer(head: str):
    spec = HEADS[head]

    def _infer(ctx: RunContext) -> RawResult:
        m: PrithviHead = ctx.model
        threshold = float(ctx.param("threshold", 0.5))
        overlap = int(ctx.param("overlap", 64))
        if not 0 <= overlap < IMG // 2:
            raise invalid("overlap must be between 0 and 255 pixels")
        ctx.progress(0.02, "reading imagery")
        stack = _read_input(ctx)
        valid = stack.valid.copy()
        if valid.sum() == 0:
            raise WorkerError("input_unavailable", "No valid pixels inside the area of interest.")
        cloud_fraction = None
        if stack.cloud is not None:
            cloud_fraction = float((stack.cloud & valid).sum() / max(valid.sum(), 1))
            if ctx.param("mask_clouds", True):
                valid &= ~stack.cloud
        temporal, location = _coords(stack, ctx.input(0).aoi)
        with ctx.timed("infer_s"):
            prob = segment(m, stack.data, temporal, location, overlap, ctx)
        ctx.progress(0.92, "measuring areas")
        area = raster.pixel_area_m2(stack.crs, stack.transform, prob.shape) if stack.crs else None
        mask = np.where(valid, (prob >= threshold).astype(np.uint8), 255).astype(np.uint8)

        res = RawResult(model={**m.info, "head": head, "temporal_embedding": bool(temporal and m.temporal)})
        name = spec["measurand"]
        if area is not None:
            def km2(t: float) -> float:
                return float(area[valid & (prob >= t)].sum() / 1e6)

            res.metric(name, km2(threshold), "km2")
            res.metric(f"{name}_at_p0.4", km2(0.4), "km2")
            res.metric(f"{name}_at_p0.6", km2(0.6), "km2")
            res.metric("valid_area", float(area[valid].sum() / 1e6), "km2")
        res.metric("positive_fraction", float((mask == 1).sum() / max(valid.sum(), 1)), "1")
        res.metric("valid_fraction", float(valid.sum() / stack.valid.size), "1")
        if cloud_fraction is not None:
            res.metric("cloud_fraction", cloud_fraction, "1")
        res.metric("threshold", threshold, "1")

        sel = stack.data[:, stack.valid]
        means = [round(float(v), 5) for v in sel.mean(1)]
        stds = [round(float(v), 5) for v in sel.std(1)]
        res.input_stats = {"band_means": means, "band_stds": stds, "bands": m.bands, "shape": list(prob.shape),
                           "cloud_fraction": cloud_fraction, **{k: v for k, v in stack.meta.items() if k != "tags"}}
        if spec["train_means"]:
            z = [(a - b) / s for a, b, s in zip(means, spec["train_means"], spec["train_stds"])]
            res.input_stats["band_z_vs_training"] = [round(v, 2) for v in z]
            if max(abs(v) for v in z) > 3:
                res.warnings.append("Band means are more than 3 standard deviations from the head's training data; "
                                    "treat the map as out of distribution.")
        if cloud_fraction is not None and cloud_fraction > 0.2:
            res.warnings.append(f"Cloud covers {cloud_fraction:.0%} of the area (limit 20%); optical {head} maps "
                                "fail under cloud.")
        if head == "flood" and any(it.get("collection") == "sentinel-2-l2a" for it in stack.meta.get("items", [])):
            res.warnings.append("Input is Sentinel-2 L2A surface reflectance; the flood head was trained on L1C "
                                "top-of-atmosphere chips, so a small domain shift is expected.")
        res.raw = {"classes": spec["classes"], "positive_class": spec["classes"][1],
                   "probability_mean": float(prob[valid].mean()), "training_data": spec["training"]}
        if stack.crs is not None:
            res.artifacts.append(LocalArtifact("mask", raster.write_cog(ctx.workdir / "mask.tif", mask, stack.crs,
                                                                        stack.transform, 255), "image/tiff"))
            p16 = np.where(valid, prob, np.nan).astype(np.float32)
            res.artifacts.append(LocalArtifact("probability", raster.write_cog(ctx.workdir / "probability.tif", p16,
                                                                               stack.crs, stack.transform, np.nan),
                                               "image/tiff"))
        else:
            np.save(ctx.workdir / "mask.npy", mask)
            res.artifacts.append(LocalArtifact("mask", ctx.workdir / "mask.npy", "application/octet-stream"))
            res.warnings.append("Input had no georeference; areas are not reported.")
        ctx.progress(1.0, "done")
        return res

    return _infer


def mock(head: str):
    spec = HEADS[head]

    def _mock(ctx: RunContext) -> RawResult:
        res = RawResult(model={"id": f"mock:{spec['repo']}"})
        res.metric(spec["measurand"], 12.5, "km2").metric("valid_fraction", 0.93, "1").metric("cloud_fraction", 0.04, "1")
        res.raw = {"classes": spec["classes"], "mock": True}
        return res

    return _mock


def selftest(head: str):
    spec = HEADS[head]

    def _st():
        def judge(pub, workdir):
            m = {x["name"]: x["value"] for x in pub["metrics"]}
            frac = m.get("positive_fraction")
            ok = frac is not None and 0.0 < frac < 0.98 and pub["raw"]["probability_mean"] == pub["raw"][
                "probability_mean"]
            return ok, (f"{spec['classes'][1]} on {frac:.1%} of the published example chip "
                        f"({spec['example'].split('/')[-1]}); expected some but not all pixels")

        return {"request": {"capability": f"model.prithvi.{'flood' if head == 'flood' else 'burn_scar'}_segmentation",
                            "inputs": [{"kind": "optical_image_stack",
                                        "source": {"type": "hf", "repo": spec["repo"], "file": spec["example"]}}],
                            "params": {"overlap": 0}},
                "judge": judge, "deadline_s": 900}

    return _st


def check() -> tuple[str, str | None]:
    try:
        import terratorch  # noqa: F401
        from terratorch.cli_tools import LightningInferenceModel  # noqa: F401
    except Exception as exc:
        return ("missing", f"terratorch is not importable: {exc}")
    return ("ok", None)


def capabilities() -> list[Capability]:
    out = []
    for head, cap_id, obj in (("flood", "model.prithvi.flood_segmentation", ["flood", "surface_water"]),
                              ("burn", "model.prithvi.burn_scar_segmentation", ["burn_scar", "wildfire"])):
        spec = HEADS[head]
        out.append(Capability(
            id=cap_id, version="1.0.0", model_key=f"prithvi-{head}", load=load(head), infer=infer(head),
            mock=mock(head), gpu=0, allow_cpu=True, status="implemented", check=check, selftest=selftest(head),
            descriptor={
                "operation": "segment",
                "consumes": [{"kind": "optical_image_stack", "constraints": {
                    "bands": ["B02", "B03", "B04", "B8A", "B11", "B12"],
                    "sensor": ["sentinel-2-l1c", "sentinel-2-l2a", "hls"], "max_cloud": 20}}],
                "produces": [{"kind": "raster_mask", "classes": spec["classes"]}],
                "measurands": ["area"], "objects": obj, "frames": ["earth_geographic"],
                "validity": {"temporal": "2015-06-23/now", "max_area_km2": raster.MAX_AOI_KM2,
                             "notes": f"Trained on {spec['training']}; optical, fails under cloud."},
                "skill": {"metric": "mIoU", "value": None, "source": "model card"},
                "cost": {"gpu_seconds": 40, "llm_tokens": 0, "data_mb": 300},
                "latency_s": {"p50": 60, "p95": 180},
                "provenance_tag": "model_prediction", "licence": "Apache-2.0",
                "params": {"threshold": "0.5", "overlap": "64 px", "mask_clouds": "true (SCL classes 3, 8, 9, 10)",
                           "band_indices": "zero-based, for GeoTIFF inputs"},
            },
            model_card={"repo": spec["repo"], "weights": spec["ckpt"], "config": spec["config"]},
        ))
    return out
