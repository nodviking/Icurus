"""NASA-IBM Lunar Foundation Model task heads on Terra.

All three heads are published fine-tunes (Hugging Face, Apache-2.0), so ICURUS needs no training:
  crater detection   nasa-ibm-ai4science/Crater-Detection-NASA-IBM-Lunar-Foundation-Model  (NAC, Faster R-CNN)
  IMP segmentation   nasa-ibm-ai4science/IMP-Segmentation-NASA-IBM-Lunar-Foundation-Model  (NAC, UNet)
  ice prospectivity  nasa-ibm-ai4science/Ice-Prospectivity-NASA-IBM-Lunar-Foundation-Model (8 polar layers)

Loading follows the official examples/crater_detection_inference.ipynb: read ``hyper_parameters.model_args``
from the checkpoint, point ``backbone_cfg`` at backbone/config.yaml, ``backbone_checkpoint_path=None`` when
the checkpoint carries the encoder, then ``<Task>.load_from_checkpoint``. Heads saved without the encoder
(the IMP card says decoder and head only) are completed from backbone/checkpoint.pt, and the worker checks
that only encoder keys came from there.
"""

from __future__ import annotations

import copy
import logging
from pathlib import Path
from typing import Any

import numpy as np

from icurus_worker import hub
from icurus_worker.capabilities import Capability, LocalArtifact, RawResult, RunContext
from icurus_worker.errors import WorkerError, invalid
from icurus_worker.io import fetch, fetch_hf

log = logging.getLogger("terra.lunarfm")

BACKBONE_REPO = "nasa-ibm-ai4science/NASA-IBM-Lunar-Foundation-Model"
LIMITS = ("Outputs are candidates that need human verification; the model keeps no geodetic reference frame. "
          "Not validated for operational decisions such as landing-site certification or hazard clearance.")
ICE_LIMIT = "Ice prospectivity is a fuzzy-overlay model of where ice could persist, not measured ice."

HEADS: dict[str, dict[str, Any]] = {
    "crater": {
        "repo": "nasa-ibm-ai4science/Crater-Detection-NASA-IBM-Lunar-Foundation-Model",
        "candidates": ["NAC_ni_lfm_ps8_s44.ckpt", "NAC_ni_lfm_ps9_s44.ckpt"], "pattern": "NAC_*.ckpt",
        "task": "LunarObjectDetectionTask",
        # train-split NAC statistics (DN/255) from the official notebook
        "norm": {"mean": [0.346548], "std": [0.159291], "source": "official crater notebook"},
        "skill": {"metric": "bbox mAP (NAC test)", "value": 0.154, "source": "model card, 5 seeds"},
    },
    "imp": {
        "repo": "nasa-ibm-ai4science/IMP-Segmentation-NASA-IBM-Lunar-Foundation-Model",
        "candidates": ["imp_segmentation/checkpoint.ckpt"], "pattern": "*.ckpt",
        "task": "LunarSegmentationTask",
        "norm": {"mean": [0.027375], "std": [0.014783], "source": "terratorch_integration/configs/imp"},
        "skill": {"metric": "IoU (IMP class, test)", "value": 0.5709, "source": "model card, 5 seeds"},
    },
    "ice": {
        "repo": "nasa-ibm-ai4science/Ice-Prospectivity-NASA-IBM-Lunar-Foundation-Model",
        "candidates": ["ni_lfm_ps8_all_modalities_s42.ckpt", "ice_prospectivity/checkpoint.ckpt"],
        "pattern": "*.ckpt", "task": "LunarPixelwiseRegressionTask",
        "norm": {  # terratorch_integration/configs/ice_prosp/ni_lfm_ps8.yaml
            "mean": {"aspect": [-0.003915, 0.009272], "CUR": [0.0], "DICE": [0.429733], "LPSR": [0.062075],
                     "LPSR_DEN": [0.062062], "LPSR_DIS": [2115.858434], "slope": [8.464441], "TMAX": [228.021751]},
            "std": {"aspect": [0.668003, 0.669717], "CUR": [0.000280], "DICE": [0.454594], "LPSR": [0.241292],
                    "LPSR_DEN": [0.195937], "LPSR_DIS": [2115.858434], "slope": [6.172140], "TMAX": [47.689147]},
            "source": "terratorch_integration/configs/ice_prosp/ni_lfm_ps8.yaml"},
        "skill": {"metric": "RMSE (test)", "value": 0.0293, "source": "model card, 5 seeds"},
    },
}
ICE_FILES = {"aspect": "ASP_SIN_COS", "CUR": "CUR", "DICE": "DICE", "LPSR": "LPSR", "LPSR_DEN": "LPSR_DEN",
             "LPSR_DIS": "LPSR_DIS", "slope": "SLOPE", "TMAX": "TMAX"}
ICE_DATASET = "nasa-ibm-ai4science/Sombench-Ice-Prospectivity-Regression"
IMP_DATASET = "nasa-ibm-ai4science/Sombench-IMP-Segmentation"
NAC_DATASET = "nasa-ibm-ai4science/Sombench-NAC-Crater-Detection"
TILE = 256


class LunarHead:
    def __init__(self, head: str, task: Any, info: dict[str, Any], norm: dict[str, Any], modalities: list[str],
                 device: str):
        self.head, self.task, self.info, self.norm, self.modalities, self.device = head, task, info, norm, modalities, device
        self.net = task.model


def _norm_from_ckpt(ckpt: dict[str, Any], default: dict[str, Any]) -> dict[str, Any]:
    dm = ckpt.get("datamodule_hyper_parameters") or {}
    if dm.get("means") is not None and dm.get("stds") is not None:
        return {"mean": dm["means"], "std": dm["stds"], "source": "checkpoint datamodule_hyper_parameters"}
    return default


def load(head: str):
    def _load(device: str, settings) -> LunarHead:
        import torch
        import terratorch_integration as ti  # noqa: F401  registers backbones, necks, tasks

        spec = HEADS[head]
        task_cls = getattr(ti, spec["task"])
        ckpt_name = hub.resolve(spec["repo"], spec["candidates"], spec["pattern"])
        ckpt_path = hub.model_file(spec["repo"], ckpt_name, settings.models_dir)
        backbone_cfg = hub.model_file(BACKBONE_REPO, "backbone/config.yaml", settings.models_dir)
        ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
        model_args = copy.deepcopy(ckpt["hyper_parameters"]["model_args"])
        model_args["backbone_cfg"] = str(backbone_cfg)
        model_args["backbone_checkpoint_path"] = None
        norm = _norm_from_ckpt(ckpt, spec["norm"])
        modalities = list(model_args.get("backbone_modalities") or ["nac"])
        sd_keys = list(ckpt.get("state_dict", {}).keys())
        has_encoder = any(".encoder." in k or k.startswith("model.encoder") for k in sd_keys)
        completed_from_backbone = False
        try:
            task = task_cls.load_from_checkpoint(str(ckpt_path), map_location="cpu", model_args=model_args)
        except RuntimeError as exc:
            if "Missing key" not in str(exc) and has_encoder:
                raise
            # head-only checkpoint: build with the pretrained encoder, then load the head on top
            bb = hub.model_file(BACKBONE_REPO, "backbone/checkpoint.pt", settings.models_dir)
            model_args["backbone_checkpoint_path"] = str(bb)
            hp = dict(ckpt["hyper_parameters"])
            hp["model_args"] = model_args
            task = task_cls(**hp)
            result = task.load_state_dict(ckpt["state_dict"], strict=False)
            if result.unexpected_keys:
                raise WorkerError("internal", "Checkpoint has keys the model does not expect.",
                                  {"unexpected": result.unexpected_keys[:10]}) from exc
            bad = [k for k in result.missing_keys if "encoder" not in k and "backbone" not in k]
            if bad:
                raise WorkerError("internal", "Checkpoint is missing non-encoder weights.", {"missing": bad[:10]}) from exc
            completed_from_backbone = True
        del ckpt
        task.eval().to(torch.device(device))
        info = hub.model_info(spec["repo"], ckpt_path, {"backbone": BACKBONE_REPO, "head": head,
                                                       "encoder_from_backbone_checkpoint": completed_from_backbone})
        return LunarHead(head, task, info, norm, modalities, device)

    return _load


# ---------- input -----------------------------------------------------------------------------------------

def read_image(path: Path) -> np.ndarray:
    """(C, H, W) float32 from GeoTIFF, PNG/JPEG or .npy."""
    suf = path.suffix.lower()
    if suf in {".tif", ".tiff"}:
        import rasterio

        with rasterio.open(path) as src:
            arr = src.read().astype(np.float32)
            if src.nodata is not None:
                arr = np.where(arr == src.nodata, np.nan, arr)
    elif suf == ".npy":
        arr = np.load(path).astype(np.float32)
        if arr.ndim == 2:
            arr = arr[None]
        elif arr.ndim == 3 and arr.shape[-1] in (1, 2, 3) and arr.shape[0] not in (1, 2, 3):
            arr = arr.transpose(2, 0, 1)
    else:
        from PIL import Image

        arr = np.asarray(Image.open(path).convert("L"), dtype=np.float32)[None]
    return arr


def _fetch_input(ctx: RunContext, index: int = 0) -> tuple[np.ndarray, dict[str, Any]]:
    inp = ctx.input(index)
    with ctx.timed("io_s"):
        path = fetch(inp.source, ctx.workdir / "in")
    return read_image(path), {"file": path.name, "source": inp.source.get("type"),
                              "tile_id": inp.source.get("tile_id") or (inp.model_extra or {}).get("tile_id")}


def _tiles(h: int, w: int, size: int = TILE, overlap: int = 32) -> list[tuple[int, int]]:
    stride = size - overlap
    ys = sorted({*range(0, max(h - size, 0) + 1, stride), max(h - size, 0)})
    xs = sorted({*range(0, max(w - size, 0) + 1, stride), max(w - size, 0)})
    return [(y, x) for y in ys for x in xs]


def _pad(a: np.ndarray, size: int = TILE) -> np.ndarray:
    _, h, w = a.shape
    if h >= size and w >= size:
        return a
    return np.pad(a, ((0, 0), (0, max(0, size - h)), (0, max(0, size - w))), mode="reflect")


# ---------- crater detection ------------------------------------------------------------------------------

def _infer_crater(ctx: RunContext) -> RawResult:
    import torch
    from torchvision.ops import nms

    m: LunarHead = ctx.model
    img, meta = _fetch_input(ctx)
    if img.shape[0] != 1:
        raise invalid("Crater detection takes a single-channel LROC NAC image (8-bit DN).")
    if np.nanmax(img) > 255 or np.nanmin(img) < 0:
        raise invalid("NAC input must be 8-bit DN (0..255) as in SOMBench; rescale the product first.")
    floor = float(ctx.param("min_score", 0.05))
    thr = float(ctx.param("score_threshold", 0.5))
    px_m = float(ctx.param("pixel_scale_m", 1.0))
    mean, std = float(m.norm["mean"][0]), float(m.norm["std"][0])
    a = np.nan_to_num(img, nan=0.0)
    H, W = a.shape[1:]
    a = _pad(a)
    boxes, scores = [], []
    tiles = _tiles(*a.shape[1:])
    dev = torch.device(m.device)
    with ctx.timed("infer_s"):
        for i, (y, x) in enumerate(tiles):
            ctx.progress(0.1 + 0.8 * i / len(tiles), f"tile {i + 1}/{len(tiles)}")
            t = (a[0, y:y + TILE, x:x + TILE] / 255.0 - mean) / std
            tensor = torch.tensor(t, dtype=torch.float32)[None, None].to(dev)
            with torch.no_grad():
                pred = m.net(tensor).output[0]
            b = pred["boxes"].float().cpu().numpy()
            s = pred["scores"].float().cpu().numpy()
            keep = s >= floor
            b, s = b[keep], s[keep]
            b[:, [0, 2]] += x
            b[:, [1, 3]] += y
            boxes.append(b)
            scores.append(s)
    b = np.concatenate(boxes) if boxes else np.zeros((0, 4), np.float32)
    s = np.concatenate(scores) if scores else np.zeros((0,), np.float32)
    if len(tiles) > 1 and len(b):
        k = nms(torch.tensor(b), torch.tensor(s), float(ctx.param("nms_iou", 0.5))).numpy()
        b, s = b[k], s[k]
    inside = (b[:, 0] < W) & (b[:, 1] < H)
    b, s = b[inside], s[inside]
    order = np.argsort(-s)
    b, s = b[order], s[order]
    diam_px = ((b[:, 2] - b[:, 0]) + (b[:, 3] - b[:, 1])) / 2 if len(b) else np.zeros(0)
    sel = s >= thr
    area_km2 = H * W * px_m * px_m / 1e6
    res = RawResult(model=m.info)
    res.metric("crater_count", int(sel.sum()), "1").metric("crater_density", float(sel.sum() / area_km2), "per km2")
    res.metric("median_crater_diameter", float(np.median(diam_px[sel]) * px_m) if sel.any() else None, "m")
    res.metric("image_area", area_km2, "km2").metric("score_threshold", thr, "1")
    res.raw = {"detections": [{"box_px": [round(float(v), 1) for v in bb], "score": round(float(sc), 4),
                               "diameter_px": round(float(d), 2), "diameter_m": round(float(d) * px_m, 2)}
                              for bb, sc, d in zip(b, s, diam_px)],
               "box_format": "x1,y1,x2,y2 in input pixels", "pixel_scale_m": px_m, "scale": "NAC"}
    res.input_stats = {"shape": [H, W], "dn_mean": float(np.nanmean(img)), "dn_std": float(np.nanstd(img)),
                       "tiles": len(tiles), "normalisation": m.norm, **meta}
    res.warnings.append(LIMITS)
    if ctx.param("pixel_scale_m") is None:
        res.warnings.append("pixel_scale_m not given; assumed 1 m (NAC). Part of the NAC benchmark is at 5 m/px.")
    return res


# ---------- IMP segmentation ------------------------------------------------------------------------------

def _dense(m: LunarHead, inputs: dict[str, np.ndarray] | np.ndarray, ctx, positive: int | None) -> np.ndarray:
    import torch

    arrays = inputs if isinstance(inputs, dict) else {m.modalities[0]: inputs}
    H, W = next(iter(arrays.values())).shape[1:]
    ph, pw = (-H) % TILE, (-W) % TILE
    padded = {k: np.pad(v, ((0, 0), (0, ph), (0, pw)), mode="reflect") for k, v in arrays.items()}
    out = np.zeros((H + ph, W + pw), np.float32)
    dev = torch.device(m.device)
    coords = [(y, x) for y in range(0, H + ph, TILE) for x in range(0, W + pw, TILE)]
    for i, (y, x) in enumerate(coords):
        ctx.progress(0.1 + 0.8 * i / len(coords), f"tile {i + 1}/{len(coords)}")
        batch = {k: torch.tensor(v[:, y:y + TILE, x:x + TILE], dtype=torch.float32)[None].to(dev)
                 for k, v in padded.items()}
        feed = batch if isinstance(inputs, dict) else batch[m.modalities[0]]
        with torch.no_grad():
            o = m.net(feed).output.float()
        if positive is None:
            tile = o.reshape(o.shape[0], -1, TILE, TILE)[0, 0]
        else:
            tile = torch.softmax(o, dim=1)[0, positive]
        out[y:y + TILE, x:x + TILE] = tile.cpu().numpy()
    return out[:H, :W]


def _infer_imp(ctx: RunContext) -> RawResult:
    m: LunarHead = ctx.model
    img, meta = _fetch_input(ctx)
    if img.shape[0] != 1:
        raise invalid("IMP segmentation takes one NAC channel (reflectance as in SOMBench IMP tiles).")
    thr = float(ctx.param("threshold", 0.5))
    px_m = float(ctx.param("pixel_scale_m", 1.0))
    valid = np.isfinite(img[0])
    x = (np.nan_to_num(img, nan=0.0) - float(m.norm["mean"][0])) / float(m.norm["std"][0])
    with ctx.timed("infer_s"):
        prob = _dense(m, x.astype(np.float32), ctx, positive=1)
    mask = np.where(valid, (prob >= thr).astype(np.uint8), 255).astype(np.uint8)
    res = RawResult(model=m.info)
    n = int((mask == 1).sum())
    res.metric("imp_fraction", n / max(int(valid.sum()), 1), "1").metric("imp_area", n * px_m * px_m, "m2")
    res.metric("imp_area_at_p0.4", float((valid & (prob >= 0.4)).sum() * px_m * px_m), "m2")
    res.metric("imp_area_at_p0.6", float((valid & (prob >= 0.6)).sum() * px_m * px_m), "m2")
    res.metric("threshold", thr, "1")
    np.save(ctx.workdir / "mask.npy", mask)
    np.save(ctx.workdir / "probability.npy", prob.astype(np.float16))
    res.artifacts += [LocalArtifact("mask", ctx.workdir / "mask.npy"), LocalArtifact("probability", ctx.workdir / "probability.npy")]
    res.raw = {"classes": ["background", "irregular_mare_patch"], "pixel_scale_m": px_m,
               "probability_mean": float(prob[valid].mean()) if valid.any() else None}
    res.input_stats = {"shape": list(prob.shape), "mean": float(np.nanmean(img)), "std": float(np.nanstd(img)),
                       "valid_fraction": float(valid.mean()), "normalisation": m.norm, **meta}
    res.warnings.append(LIMITS)
    return res


# ---------- ice prospectivity -----------------------------------------------------------------------------

def _ice_inputs(ctx: RunContext) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    """Either one input per modality (``name`` = modality key), or one ``hf`` input with ``prefix`` naming a
    SOMBench tile (e.g. patch_0000_0001_80N) whose eight layer files are fetched together."""
    m: LunarHead = ctx.model
    layers: dict[str, np.ndarray] = {}
    meta: dict[str, Any] = {}
    first = ctx.input(0)
    with ctx.timed("io_s"):
        if first.source.get("type") == "hf" and first.source.get("prefix"):
            pre = first.source["prefix"]
            repo = first.source.get("repo", ICE_DATASET)
            for mod in m.modalities:
                p = fetch_hf(repo, f"{pre}_{ICE_FILES[mod]}.tif", repo_type="dataset")
                layers[mod] = read_image(p)
            meta["tile_id"] = pre
        else:
            for inp in ctx.inputs:
                if inp.name not in ICE_FILES:
                    raise invalid(f"Each ice input needs name = one of {sorted(ICE_FILES)}.")
                layers[inp.name] = read_image(fetch(inp.source, ctx.workdir / "in"))
    missing = [k for k in m.modalities if k not in layers]
    if missing:
        raise invalid("Missing ice-prospectivity layers.", {"missing": missing})
    return layers, meta


def _infer_ice(ctx: RunContext) -> RawResult:
    m: LunarHead = ctx.model
    layers, meta = _ice_inputs(ctx)
    px_m = float(ctx.param("pixel_scale_m", 240.0))
    feed, valid = {}, None
    for mod in m.modalities:
        a = layers[mod]
        mu = np.asarray(m.norm["mean"][mod], np.float32)[:, None, None]
        sd = np.asarray(m.norm["std"][mod], np.float32)[:, None, None]
        if a.shape[0] != mu.shape[0]:
            raise invalid(f"Layer {mod} has {a.shape[0]} channels, expected {mu.shape[0]}.")
        v = np.isfinite(a).all(0)
        valid = v if valid is None else valid & v
        feed[mod] = ((np.nan_to_num(a, nan=0.0) - mu) / sd).astype(np.float32)
    with ctx.timed("infer_s"):
        pred = _dense(m, feed, ctx, positive=None)
    clipped = np.clip(pred, 0, 1)
    sel = clipped[valid]
    res = RawResult(model=m.info)
    res.metric("prospectivity_mean", float(sel.mean()), "1").metric("prospectivity_p90", float(np.percentile(sel, 90)), "1")
    res.metric("prospectivity_max", float(sel.max()), "1")
    res.metric("fraction_above_0.5", float((sel >= 0.5).mean()), "1")
    res.metric("area_above_0.5", float((sel >= 0.5).sum() * px_m * px_m / 1e6), "km2")
    np.save(ctx.workdir / "prospectivity.npy", pred.astype(np.float32))
    res.artifacts.append(LocalArtifact("prospectivity", ctx.workdir / "prospectivity.npy"))
    res.raw = {"range_raw": [float(pred.min()), float(pred.max())], "clipped_to": [0, 1], "pixel_scale_m": px_m,
               "modalities": m.modalities, "meaning": ICE_LIMIT}
    res.input_stats = {"shape": list(pred.shape), "valid_fraction": float(valid.mean()),
                       "layer_means": {k: [float(x) for x in np.nanmean(v, axis=(1, 2))] for k, v in layers.items()},
                       "normalisation_source": m.norm.get("source"), **meta}
    res.warnings += [ICE_LIMIT, LIMITS]
    return res


INFER = {"crater": _infer_crater, "imp": _infer_imp, "ice": _infer_ice}


# ---------- mock, self-test, registration ----------------------------------------------------------------

def _mock(head: str):
    def m(ctx: RunContext) -> RawResult:
        r = RawResult(model={"id": f"mock:{HEADS[head]['repo']}"})
        if head == "crater":
            r.metric("crater_count", 17, "1").raw = {"detections": [{"box_px": [10, 10, 30, 30], "score": 0.9}]}
        elif head == "imp":
            r.metric("imp_fraction", 0.12, "1")
        else:
            r.metric("prospectivity_mean", 0.31, "1")
        return r

    return m


def _iou(a: list[float], b: list[float]) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _selftest(head: str):
    if head == "crater":
        sample = "images/NAC_DTM_HLNDPHOTOM2_PHO_E011N1499__standard_box3__r0_c225.npy"  # official notebook tile

        def st():
            def judge(pub, workdir):
                import json

                ann = json.load(open(fetch_hf(NAC_DATASET, "annotations_min5px_test.json", "dataset")))
                img_id = next(im["id"] for im in ann["images"] if im["file_name"] == sample)
                gt = [[a["bbox"][0], a["bbox"][1], a["bbox"][0] + a["bbox"][2], a["bbox"][1] + a["bbox"][3]]
                      for a in ann["annotations"] if a["image_id"] == img_id]
                pred = [d["box_px"] for d in pub["raw"]["detections"] if d["score"] >= 0.5]
                hit = sum(1 for g in gt if any(_iou(g, p) >= 0.5 for p in pred))
                recall = hit / max(len(gt), 1)
                return recall >= 0.3, (f"recall {recall:.0%} at IoU 0.5 on SOMBench NAC test tile ({hit}/{len(gt)} "
                                       f"labelled craters, {len(pred)} detections >= 0.5); pass >= 30%")

            return {"request": {"inputs": [{"kind": "lunar_tile_bundle", "source": {
                "type": "hf", "repo": NAC_DATASET, "file": sample, "repo_type": "dataset"}}],
                "params": {"pixel_scale_m": 1.0}}, "judge": judge}

        return st
    if head == "imp":
        def st():
            files = hub.list_files(IMP_DATASET, "dataset", "all/*_img.tif")
            try:
                test_ids = Path(fetch_hf(IMP_DATASET, "test.txt", "dataset")).read_text().split()
                pick = next(f for f in files if any(Path(t).stem.replace("_img", "") in f for t in test_ids))
            except Exception:
                pick = files[0]

            def judge(pub, workdir):
                lab = read_image(fetch_hf(IMP_DATASET, pick.replace("_img.tif", "_mask.tif"), "dataset"))[0]
                pred = np.load(workdir / "mask.npy")
                valid = (pred != 255) & (lab >= 0)
                p, t = (pred == 1) & valid, (lab == 1) & valid
                union = (p | t).sum()
                iou = float((p & t).sum() / union) if union else 1.0
                return iou >= 0.3, (f"IMP IoU {iou:.2f} against the label of {pick} "
                                    f"(model card test IoU 0.57); pass >= 0.30")

            return {"request": {"inputs": [{"kind": "lunar_tile_bundle", "source": {
                "type": "hf", "repo": IMP_DATASET, "file": pick, "repo_type": "dataset"}}]}, "judge": judge}

        return st

    def st():
        from huggingface_hub import HfApi

        pro = [f for f in HfApi().list_repo_tree(ICE_DATASET, repo_type="dataset") if f.path.endswith("_PRO.tif")]
        pro.sort(key=lambda f: -(getattr(f, "size", 0) or 0))  # most structure first
        prefix = pro[0].path[: -len("_PRO.tif")]

        def judge(pub, workdir):
            lab = read_image(fetch_hf(ICE_DATASET, f"{prefix}_PRO.tif", "dataset"))[0]
            pred = np.clip(np.load(workdir / "prospectivity.npy"), 0, 1)
            ok = np.isfinite(lab) & (lab >= 0)
            rmse = float(np.sqrt(np.mean((pred[ok] - lab[ok]) ** 2)))
            return rmse <= 0.10, f"RMSE {rmse:.3f} against the label of {prefix} (model card test RMSE 0.029); pass <= 0.10"

        return {"request": {"inputs": [{"kind": "lunar_tile_bundle", "source": {
            "type": "hf", "repo": ICE_DATASET, "prefix": prefix}}]}, "judge": judge}

    return st


def check() -> tuple[str, str | None]:
    try:
        import terratorch_integration  # noqa: F401
    except Exception as exc:
        return ("missing", "terratorch_integration (NASA-IBM-Lunar-Foundation-Model repo) is not importable: "
                f"{type(exc).__name__}: {exc}")
    return ("ok", None)


def capabilities() -> list[Capability]:
    defs = [
        ("crater", "model.lunarfm.crater_detection", "detect", "object_list_with_geometry",
         ["crater_count", "crater_density", "crater_diameter"], ["crater"],
         "LROC NAC single band, 8-bit DN, ~1 m/px, tiled at 256 px. WAC (100 m) head published but not wired."),
        ("imp", "model.lunarfm.mare_patch_segmentation", "segment", "raster_mask", ["area"],
         ["irregular_mare_patch"], "LROC NAC reflectance, ~1 m/px, 256 px tiles, frozen encoder head."),
        ("ice", "model.lunarfm.ice_prospectivity", "measure", "gridded_field_2d", ["ice_prospectivity"],
         ["polar_ice"], "Eight polar layers at 240 m/px (DICE, TMAX, LPSR, LPSR_DEN, LPSR_DIS, slope, aspect, CUR). "
                        + ICE_LIMIT),
    ]
    out = []
    for head, cid, op, produces, meas, objs, notes in defs:
        spec = HEADS[head]
        out.append(Capability(
            id=cid, version="1.0.0", model_key=f"lunarfm-{head}", load=load(head), infer=INFER[head], mock=_mock(head),
            gpu=1, allow_cpu=True, status="experimental", check=check, selftest=_selftest(head),
            descriptor={"operation": op, "consumes": [{"kind": "lunar_tile_bundle"}], "produces": [{"kind": produces}],
                        "measurands": meas, "objects": objs, "frames": ["selenographic"],
                        "validity": {"notes": notes + " " + LIMITS}, "skill": spec["skill"],
                        "cost": {"gpu_seconds": 5, "llm_tokens": 0, "data_mb": 5}, "latency_s": {"p50": 20, "p95": 90},
                        "provenance_tag": "model_prediction", "licence": "Apache-2.0"},
            model_card={"repo": spec["repo"], "backbone": BACKBONE_REPO},
        ))
    return out
