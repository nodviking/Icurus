"""Plumbing tests for Cosmos with RANDOM weights: SeisBench annotate/classify on ObsPy's bundled event,
Zoobot preprocessing, Dirichlet-to-vote-fraction maths on the GZ DECaLS DR5 schema, and the embedding path.
They check wiring and maths, not model skill."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent.parent / "common")]

from fastapi.testclient import TestClient  # noqa: E402

from icurus_worker.app import WorkerRuntime, create_app  # noqa: E402
from icurus_worker.auth import sign  # noqa: E402
from icurus_worker.settings import Settings  # noqa: E402

TOKEN, SECRET = "t" * 32, "s" * 48


def _call(c, method, path, body=None):
    raw = b"" if body is None else json.dumps(body).encode()
    return c.request(method, path, content=raw, headers={"Authorization": f"Bearer {TOKEN}",
                                                         "Content-Type": "application/json",
                                                         **sign(SECRET, method, path, raw)})


def _run(tmp_path, caps, body):
    s = Settings(worker="cosmos", token=TOKEN, signing_secret=SECRET, root=tmp_path, idle_unload_s=0)
    s.validate()
    with TestClient(create_app(WorkerRuntime(s, caps))) as c:
        assert _call(c, "POST", "/v1/tasks", body).status_code == 202
        for _ in range(600):
            r = _call(c, "GET", f"/v1/tasks/{body['task_id']}").json()
            if r["status"] in {"succeeded", "failed"}:
                return r, s
            time.sleep(0.1)
    raise AssertionError("timeout")


@pytest.mark.parametrize("arch,cap_id", [("PhaseNet", "model.phasenet.pick"), ("EQTransformer", "model.eqtransformer.detect")])
def test_seisbench_through_api(tmp_path, arch, cap_id):
    import seisbench.models as sbm
    import torch

    from cosmos_worker import seis_adapter as sa

    torch.manual_seed(0)
    cap = next(c for c in sa.capabilities() if c.id == cap_id)
    weights = "stead" if arch == "PhaseNet" else "original"

    def load(device, s):
        h = sa.SeisModels(arch, device)
        h._m[weights] = getattr(sbm, arch)().eval()  # random init: weights host is not reachable here
        return h

    cap.load = load
    r, _ = _run(tmp_path, [cap], {"task_id": "s1", "capability": cap_id, "deadline_s": 120,
                                  "inputs": [{"kind": "seismic_waveform_3c", "source": {"type": "example"}}]})
    assert r["status"] == "succeeded", r["error"]
    m = {x["name"]: x["value"] for x in r["metrics"]}
    assert m["stations_used"] == 1 and m["window"] == pytest.approx(30 / 3600, rel=0.01)
    assert r["model"]["weights"] == weights and "default" in r["model"]["weights_choice"]
    traces = r["raw"]["probability_traces"]
    assert {t.rsplit("_", 1)[1] for t in traces} >= {"P", "S"}
    assert all(t["sampling_hz"] == pytest.approx(10.0) for t in traces.values())
    assert r["input_stats"]["noise_std_counts"]  # pre-event noise per trace
    assert any("zero-padded" in w for w in r["warnings"])


def test_preprocess_rejects_incomplete_and_renames_horizontals():
    import obspy

    from cosmos_worker.seis_adapter import preprocess

    st = obspy.read()
    st[1].stats.channel = "EH1"
    st[2].stats.channel = "EH2"
    st2 = st.copy()
    for tr in st2:
        tr.stats.station = "ONLYZ"
    st2 = st2.select(channel="EHZ")
    out, used, rejected, _ = preprocess(st + st2)
    assert used == ["BW.RJOB..EH"] and rejected[0]["station"].startswith("BW.ONLYZ")
    assert sorted(tr.stats.channel for tr in out) == ["EHE", "EHN", "EHZ"]
    assert all(tr.stats.sampling_rate == 100.0 for tr in out)


def test_zoobot_vote_fractions_on_dr5_schema():
    from zoobot.shared.schemas import decals_dr5_ortho_schema as schema

    from cosmos_worker.zoobot_adapter import vote_fractions

    rng = np.random.default_rng(0)
    conc = rng.uniform(1, 30, len(schema.label_cols))
    vf = vote_fractions(conc, schema)
    for d in vf.values():
        assert sum(d["answers"].values()) == pytest.approx(1.0)
    sf = vf["smooth-or-featured-dr5"]["answers"]["featured-or-disk"]
    assert vf["smooth-or-featured-dr5"]["p_asked"] == 1.0
    assert vf["disk-edge-on-dr5"]["p_asked"] == pytest.approx(sf)  # asked only after "featured or disk"
    no_edge = vf["disk-edge-on-dr5"]["answers"]["no"]
    assert vf["has-spiral-arms-dr5"]["p_asked"] == pytest.approx(sf * no_edge)


def _jpeg(path: Path):
    from PIL import Image

    yy, xx = np.mgrid[:424, :424]
    g = np.exp(-((yy - 212) ** 2 + (xx - 212) ** 2) / (2 * 40.0 ** 2))
    Image.fromarray((np.stack([g, g * 0.9, g * 0.7], -1) * 255).astype(np.uint8)).save(path)
    return path


def test_zoobot_tree_and_embedding_paths(tmp_path, monkeypatch):
    import timm
    from zoobot.pytorch.training.finetune import FinetuneableZoobotTree
    from zoobot.shared.schemas import decals_dr5_ortho_schema

    from cosmos_worker import zoobot_adapter as za

    img = _jpeg(tmp_path / "g.jpg")
    monkeypatch.setattr(za, "fetch", lambda src, d: img)
    enc = timm.create_model("convnext_nano", pretrained=False, num_classes=0)
    tree = FinetuneableZoobotTree(encoder=enc, schema=decals_dr5_ortho_schema)
    caps = {c.id: c for c in za.capabilities()}
    caps["model.zoobot.morphology"].load = lambda d, s: za.Tree(tree.eval(), tree.schema, d, {"id": "RANDOM"})
    caps["model.zoobot.morphology"].check = None
    r, _ = _run(tmp_path / "a", [caps["model.zoobot.morphology"]], {
        "task_id": "z1", "capability": "model.zoobot.morphology",
        "inputs": [{"kind": "galaxy_cutout", "source": {"type": "url", "url": "http://unused/g.jpg"}}]})
    assert r["status"] == "succeeded", r["error"]
    assert len(r["raw"]["concentrations"]) == len(decals_dr5_ortho_schema.label_cols)
    assert all(v > 0 for v in r["raw"]["concentrations"].values())  # Dirichlet concentrations are positive
    assert r["input_stats"]["image_shape"] == [424, 424, 3]

    caps["model.zoobot.embedding"].load = lambda d, s: za.Encoder(enc.eval(), "convnext_nano", d, {"id": "RANDOM"})
    r, s = _run(tmp_path / "b", [caps["model.zoobot.embedding"]], {
        "task_id": "z2", "capability": "model.zoobot.embedding", "params": {"reference_embeddings": {"self": [1.0] * 640}},
        "inputs": [{"kind": "galaxy_cutout", "source": {"type": "url", "url": "http://unused/g.jpg"}}]})
    assert r["status"] == "succeeded", r["error"]
    assert len(r["raw"]["embedding"]) == enc.num_features == 640
    assert "self" in r["raw"]["cosine_similarity"]


def test_zoobot_transform_matches_galaxy_datasets():
    from cosmos_worker.zoobot_adapter import _tensor

    t = _tensor(np.full((424, 424, 3), 255, np.uint8))
    assert tuple(t.shape) == (1, 3, 224, 224) and float(t.max()) <= 1.0  # 0..1, no normalisation


def test_morphology_unavailable_without_head(monkeypatch):
    from cosmos_worker import zoobot_adapter as za

    monkeypatch.delenv("ZOOBOT_TREE_CHECKPOINT", raising=False)
    status, reason = za.capabilities()[0].availability(mock=False)
    assert status == "unavailable" and "tree head" in reason


def test_blank_cutout_is_input_unavailable(tmp_path, monkeypatch):
    import threading

    from PIL import Image

    from cosmos_worker import zoobot_adapter as za
    from icurus_worker.capabilities import RunContext
    from icurus_worker.errors import WorkerError
    from icurus_worker.protocol import InputRef

    p = tmp_path / "b.jpg"
    Image.fromarray(np.zeros((64, 64, 3), np.uint8)).save(p)
    monkeypatch.setattr(za, "fetch", lambda src, d: p)
    ctx = RunContext("t", "c", [InputRef(kind="galaxy_cutout", source={"type": "url", "url": "http://x"})], {}, None,
                     "cpu", tmp_path, None, threading.Event(), time.time() + 9, lambda f, m: None)
    with pytest.raises(WorkerError) as e:
        za.cutout(ctx)
    assert e.value.code == "input_unavailable"
