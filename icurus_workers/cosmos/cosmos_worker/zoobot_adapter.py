"""Zoobot 2.0 on Cosmos.

What is published (verified 31 Oct 2026): ENCODERS only, e.g. ``mwalmsley/zoobot-encoder-convnext_nano``
(timm, 15.6M parameters, trained on GZ Evo). No Galaxy Zoo decision-tree head is published, so

* ``model.zoobot.embedding`` runs now: the encoder's representation of a cutout (similarity, anomaly search).
* ``model.zoobot.morphology`` needs a FinetuneableZoobotTree checkpoint (``ZOOBOT_TREE_CHECKPOINT``), trained
  with ``train_zoobot_tree.py`` on GZ DECaLS DR5 votes. Without it the capability reports ``unavailable``
  instead of inventing vote fractions. Catalogued galaxies are answered from the GZ DESI catalogue on the
  backend (data.gzdesi.lookup), which is Zoobot's published output for 8.7 million galaxies.

Preprocessing is Zoobot's own inference view: ``galaxy_datasets.transforms.get_galaxy_transform(
minimal_view_config())`` (fixed 1.2x zoom, resize to 224 px, values 0..1, no normalisation).
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

import numpy as np

from icurus_worker.capabilities import Capability, LocalArtifact, RawResult, RunContext
from icurus_worker.errors import WorkerError, invalid, unavailable_input
from icurus_worker.io import download, fetch

log = logging.getLogger("cosmos.zoobot")

ENCODER = os.environ.get("ZOOBOT_ENCODER", "mwalmsley/zoobot-encoder-convnext_nano")
CUTOUT = "https://www.legacysurvey.org/viewer/jpeg-cutout"
LIMIT = ("Predicts what Galaxy Zoo volunteers would answer, not physical truth; unreliable for faint, distant or "
         "very small galaxies.")


def tree_checkpoint() -> str | None:
    return os.environ.get("ZOOBOT_TREE_CHECKPOINT") or None


# ---------- cutouts ---------------------------------------------------------------------------------------

def cutout(ctx: RunContext) -> tuple[np.ndarray, dict[str, Any]]:
    """(H, W, 3) uint8 RGB cutout plus metadata. ``sky`` sources fetch a Legacy Surveys JPEG cutout.

    GZ DESI images are 424 px JPEGs whose pixel scale grows with galaxy size; give ``pixscale`` from the
    galaxy's radius when known (default 0.262 arcsec/px, the native DECam scale)."""
    from PIL import Image

    src = ctx.input(0).source
    meta: dict[str, Any] = {}
    if src.get("type") == "sky":
        ra, dec = float(src["ra"]), float(src["dec"])
        if not (0 <= ra < 360 and -90 <= dec <= 90):
            raise invalid("ra must be in [0, 360) and dec in [-90, 90] degrees.")
        layer = src.get("layer", "ls-dr10")
        pixscale = float(src.get("pixscale", 0.262))
        size = int(src.get("size", 424))
        url = f"{CUTOUT}?ra={ra:.6f}&dec={dec:.6f}&layer={layer}&pixscale={pixscale}&size={size}"
        with ctx.timed("io_s"):
            path = download(url, ctx.workdir / "in", f"cutout_{ra:.5f}_{dec:.5f}_{layer}_{pixscale}.jpg")
        meta = {"cutout_url": url, "ra": ra, "dec": dec, "layer": layer, "pixscale_arcsec": pixscale, "size_px": size}
    else:
        with ctx.timed("io_s"):
            path = fetch(src, ctx.workdir / "in")
        meta = {"file": path.name, "pixscale_arcsec": src.get("pixscale")}
    img = np.asarray(Image.open(path).convert("RGB"))
    # Legacy Surveys returns exactly black pixels outside its footprint; dark sky around a galaxy is not black
    blank = float((img.max(axis=2) == 0).mean())
    meta["blank_fraction"] = round(blank, 4)
    if blank > 0.9 or float(img.std()) < 0.5:
        raise unavailable_input("The cutout is mostly empty: the position is probably outside the survey footprint.",
                                meta)
    return img, meta


def _transform():
    from galaxy_datasets.transforms import get_galaxy_transform, minimal_view_config

    return get_galaxy_transform(minimal_view_config())


def _tensor(img: np.ndarray):
    import torch

    t = torch.from_numpy(np.ascontiguousarray(img.transpose(2, 0, 1)))  # CHW uint8, as galaxy-datasets expects
    return _transform()(t).float()[None]


# ---------- models ----------------------------------------------------------------------------------------

class Encoder:
    def __init__(self, net, name, device, info):
        self.net, self.name, self.device, self.info = net, name, device, info


def load_encoder(device: str, settings) -> Encoder:
    import timm
    import torch

    net = timm.create_model(f"hf_hub:{ENCODER}", pretrained=True, num_classes=0)
    net.eval().to(torch.device(device))
    from icurus_worker import hub

    return Encoder(net, ENCODER, device, {"id": ENCODER, "revision": hub.revision(ENCODER), "kind": "encoder",
                                         "feature_dim": int(net.num_features)})


class Tree:
    def __init__(self, model, schema, device, info):
        self.model, self.schema, self.device, self.info = model, schema, device, info


def _resolve_ckpt(spec: str, settings) -> Path:
    if spec.startswith("hf:"):
        repo, _, file = spec[3:].partition("::")
        from icurus_worker import hub

        return hub.model_file(repo, file, settings.models_dir)
    p = Path(spec)
    if not p.exists():
        raise WorkerError("model_not_loaded", f"ZOOBOT_TREE_CHECKPOINT {spec} does not exist.")
    return p


def load_tree(device: str, settings) -> Tree:
    import torch
    from zoobot.pytorch.training.finetune import FinetuneableZoobotTree

    from icurus_worker import hub

    spec = tree_checkpoint()
    if not spec:
        raise WorkerError("model_not_loaded", "No Zoobot tree head configured (ZOOBOT_TREE_CHECKPOINT).")
    path = _resolve_ckpt(spec, settings)
    model = FinetuneableZoobotTree.load_from_checkpoint(str(path), map_location="cpu")
    model.eval().to(torch.device(device))
    return Tree(model, model.schema, device, {"id": spec, "file": path.name, "sha256": hub.fingerprint(path),
                                             "encoder": getattr(model.hparams, "name", None) or "from checkpoint",
                                             "answers": len(model.schema.label_cols)})


# ---------- inference -------------------------------------------------------------------------------------

def vote_fractions(conc: np.ndarray, schema) -> dict[str, Any]:
    """Expected vote fraction per answer = alpha_a / sum(alpha over the question's answers) (mean of the
    predicted Dirichlet), plus the chance a volunteer is asked the question at all, from the tree dependencies."""
    cols = list(schema.label_cols)
    idx = {c: i for i, c in enumerate(cols)}
    out: dict[str, Any] = {}
    for q, answers in schema.question_answer_pairs.items():
        keys = [q + a for a in answers]
        a = np.array([conc[idx[k]] for k in keys], dtype=np.float64)
        total = a.sum()
        out[q] = {"answers": {k[len(q) + 1:] if k.startswith(q + "_") else k: float(v / total) for k, v in zip(keys, a)},
                  "concentration_total": float(total)}
    deps = getattr(schema, "dependencies", {}) or {}

    def asked(q: str, depth=0) -> float:
        parent = deps.get(q)
        if parent is None or depth > 10:
            return 1.0
        cands = [qq for qq in schema.question_answer_pairs if parent.startswith(qq + "_")]
        pq = max(cands, key=len) if cands else None
        if pq is None:
            return 1.0
        frac = out[pq]["answers"].get(parent[len(pq) + 1:], 0.0)
        return asked(pq, depth + 1) * frac

    for q in out:
        out[q]["p_asked"] = float(asked(q))
    return out


def infer_morphology(ctx: RunContext) -> RawResult:
    import torch

    m: Tree = ctx.model
    img, meta = cutout(ctx)
    x = _tensor(img).to(m.device)
    with ctx.timed("infer_s"), torch.no_grad():
        conc = m.model(x).float().cpu().numpy()[0]
    vf = vote_fractions(conc, m.schema)
    res = RawResult(model=m.info)
    for q, d in vf.items():
        top = max(d["answers"], key=d["answers"].get)
        res.metric(f"{q}:{top}", d["answers"][top], "vote_fraction")
    res.raw = {"vote_fractions": vf, "concentrations": {c: float(v) for c, v in zip(m.schema.label_cols, conc)},
               "schema_questions": list(m.schema.question_answer_pairs), "encoder": m.info.get("encoder")}
    res.input_stats = {**meta, "image_shape": list(img.shape), "pixel_mean": float(img.mean())}
    res.warnings.append(LIMIT)
    if (meta.get("pixscale_arcsec") or 0.262) <= 0.262 and meta.get("size_px", 424) <= 256:
        res.warnings.append("Small cutout at native scale; a large galaxy may not fit in the frame.")
    return res


def infer_embedding(ctx: RunContext) -> RawResult:
    import torch

    m: Encoder = ctx.model
    img, meta = cutout(ctx)
    x = _tensor(img).to(m.device)
    with ctx.timed("infer_s"), torch.no_grad():
        v = m.net(x).float().cpu().numpy()[0]
    res = RawResult(model=m.info)
    res.metric("feature_dim", int(v.shape[0]), "1").metric("feature_norm", float(np.linalg.norm(v)), "1")
    np.save(ctx.workdir / "embedding.npy", v.astype(np.float32))
    res.artifacts.append(LocalArtifact("embedding", ctx.workdir / "embedding.npy"))
    refs = ctx.param("reference_embeddings")  # optional {name: [floats]} to rank by cosine similarity
    if isinstance(refs, dict) and refs:
        u = v / (np.linalg.norm(v) + 1e-12)
        sims = {k: float(np.dot(u, np.asarray(r) / (np.linalg.norm(r) + 1e-12))) for k, r in refs.items()
                if len(r) == len(v)}
        res.raw["cosine_similarity"] = dict(sorted(sims.items(), key=lambda kv: -kv[1]))
    res.raw.update({"embedding": [round(float(z), 5) for z in v], "encoder": m.name,
                    "note": "Encoder representation, not a morphology answer."})
    res.input_stats = {**meta, "image_shape": list(img.shape)}
    return res


def mock_morph(ctx):
    return RawResult(model={"id": "mock:zoobot-tree"}, raw={"mock": True}).metric(
        "smooth-or-featured:featured-or-disk", 0.8, "vote_fraction")


def mock_emb(ctx):
    return RawResult(model={"id": f"mock:{ENCODER}"}, raw={"mock": True}).metric("feature_dim", 640, "1")


def check_tree() -> tuple[str, str | None]:
    try:
        import zoobot  # noqa: F401
        import galaxy_datasets  # noqa: F401
    except Exception as exc:
        return ("missing", f"zoobot/galaxy-datasets not importable: {exc}")
    if not tree_checkpoint():
        return ("missing", "Needs a trained Galaxy Zoo decision-tree head: no published Zoobot 2.0 checkpoint has one. "
                           "Train it with cosmos/train_zoobot_tree.py and set ZOOBOT_TREE_CHECKPOINT.")
    return ("ok", None)


def check_encoder() -> tuple[str, str | None]:
    try:
        import timm  # noqa: F401
        import galaxy_datasets  # noqa: F401
    except Exception as exc:
        return ("missing", f"timm/galaxy-datasets not importable: {exc}")
    return ("ok", None)


M51 = {"type": "sky", "ra": 202.4696, "dec": 47.1952, "layer": "ls-dr9", "pixscale": 2.0, "size": 424}


def st_morph():
    def judge(pub, workdir):
        vf = pub["raw"]["vote_fractions"]
        q = next((k for k in vf if k.startswith("smooth-or-featured")), None)
        f = vf[q]["answers"].get("featured-or-disk") if q else None
        return (f is not None and f > 0.5), f"M51 (grand-design spiral): featured-or-disk fraction {f}; pass > 0.5"

    return {"request": {"inputs": [{"kind": "galaxy_cutout", "source": M51}]}, "judge": judge}


def st_emb():
    def judge(pub, workdir):
        m = {x["name"]: x["value"] for x in pub["metrics"]}
        ok = m.get("feature_dim", 0) > 0 and np.isfinite(m.get("feature_norm", np.nan)) and m["feature_norm"] > 0
        return ok, f"M51 encoder vector: {m.get('feature_dim')} dims, norm {m.get('feature_norm'):.2f}"

    return {"request": {"inputs": [{"kind": "galaxy_cutout", "source": M51}]}, "judge": judge}


def capabilities() -> list[Capability]:
    base = {"consumes": [{"kind": "galaxy_cutout", "constraints": {"bands": "g,r,z JPEG (Legacy Surveys)"}}],
            "frames": ["sky_icrs"], "licence": "GPL-3.0", "provenance_tag": "model_prediction"}
    return [
        Capability(id="model.zoobot.morphology", version="1.0.0", model_key="zoobot-tree", load=load_tree,
                   infer=infer_morphology, mock=mock_morph, gpu=0, allow_cpu=True, status="implemented",
                   check=check_tree, selftest=st_morph,
                   descriptor={**base, "operation": "classify", "produces": [{"kind": "morphology_vector"}],
                               "measurands": ["morphology_fraction"], "objects": ["galaxy"],
                               "validity": {"notes": LIMIT + " Requires a trained tree head (see README)."},
                               "skill": {"metric": "Dirichlet-multinomial loss", "value": None,
                                         "source": "set from the head's validation run"},
                               "cost": {"gpu_seconds": 1, "llm_tokens": 0, "data_mb": 1},
                               "latency_s": {"p50": 5, "p95": 20}},
                   model_card={"encoder": ENCODER, "head": "ZOOBOT_TREE_CHECKPOINT"}),
        Capability(id="model.zoobot.embedding", version="1.0.0", model_key="zoobot-encoder", load=load_encoder,
                   infer=infer_embedding, mock=mock_emb, gpu=0, allow_cpu=True, status="experimental",
                   check=check_encoder, selftest=st_emb,
                   descriptor={**base, "operation": "characterise", "produces": [{"kind": "embedding"}],
                               "measurands": [], "objects": ["galaxy"],
                               "validity": {"notes": "Representation for similarity search; not an answer by itself."},
                               "cost": {"gpu_seconds": 1, "llm_tokens": 0, "data_mb": 1},
                               "latency_s": {"p50": 5, "p95": 20}},
                   model_card={"encoder": ENCODER}),
    ]
