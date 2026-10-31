"""Plumbing tests for Terra adapters with RANDOM weights (real weights are not reachable from CI).

They prove that the published configs build under the pinned TerraTorch, that preprocessing, tiling,
forward calls, area accounting and artifact writing work end to end through the worker API. They do NOT
show model skill: that is what the Kaggle self-test (real weights, benchmark tiles) is for.
"""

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


def _client(tmp_path, caps):
    s = Settings(worker="terra", token=TOKEN, signing_secret=SECRET, root=tmp_path, idle_unload_s=0)
    s.validate()
    return TestClient(create_app(WorkerRuntime(s, caps)))


def _call(c, method, path, body=None):
    raw = b"" if body is None else json.dumps(body).encode()
    return c.request(method, path, content=raw, headers={"Authorization": f"Bearer {TOKEN}",
                                                         "Content-Type": "application/json",
                                                         **sign(SECRET, method, path, raw)})


def _wait(c, tid, timeout=600):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = _call(c, "GET", f"/v1/tasks/{tid}").json()
        if r["status"] in {"succeeded", "failed", "cancelled"}:
            return r
        time.sleep(0.5)
    raise AssertionError("timeout")


def _geotiff(path: Path, h=600, w=700, bands=6, res=10.0):
    import rasterio
    from rasterio.transform import from_origin

    rng = np.random.default_rng(0)
    data = (rng.random((bands, h, w)) * 3000 + 200).astype(np.uint16)
    data[:, :50, :50] = 0  # nodata corner
    with rasterio.open(path, "w", driver="GTiff", height=h, width=w, count=bands, dtype="uint16",
                       crs="EPSG:32644", transform=from_origin(300000, 3400000, res, res), nodata=0) as dst:
        dst.write(data)
    return path


@pytest.fixture(scope="module")
def random_flood_head():
    from terratorch.cli_tools import LightningInferenceModel
    import yaml

    from terra_worker import prithvi

    cfg_path = HERE / "fixtures" / "sen1floods11_reconstructed.yaml"
    lm = LightningInferenceModel.from_config(str(cfg_path), None)
    lm.model.eval()
    return prithvi.PrithviHead("flood", lm, yaml.safe_load(cfg_path.read_text()),
                               {"id": "RANDOM-WEIGHTS-TEST", "sha256": None}, "cpu")


def test_prithvi_flood_end_to_end(tmp_path, random_flood_head, monkeypatch):
    from terra_worker import prithvi

    caps = [c for c in prithvi.capabilities() if c.id == "model.prithvi.flood_segmentation"]
    caps[0].load = lambda device, s: random_flood_head
    caps[0].check = None
    tif = _geotiff(tmp_path / "scene.tif")
    with _client(tmp_path / "w", caps) as c:
        body = {"task_id": "flood1", "capability": "model.prithvi.flood_segmentation",
                "inputs": [{"kind": "optical_image_stack", "source": {"type": "url", "url": "http://unused"}}],
                "params": {"overlap": 64}, "deadline_s": 900}
        monkeypatch.setattr(prithvi, "fetch", lambda src, d: tif)
        assert _call(c, "POST", "/v1/tasks", body).status_code == 202
        r = _wait(c, "flood1")
    assert r["status"] == "succeeded", r["error"]
    m = {x["name"]: x for x in r["metrics"]}
    assert m["water_area"]["unit"] == "km2"
    # 600x700 px at 10 m minus a 50x50 nodata corner, UTM areal scale ~0.9992 -> ~41.75 km2 valid
    assert abs(m["valid_area"]["value"] - (600 * 700 - 2500) * 100 / 1e6) < 0.1
    assert m["water_area_at_p0.6"]["value"] <= m["water_area"]["value"] <= m["water_area_at_p0.4"]["value"]
    assert 0 < m["valid_fraction"]["value"] < 1
    assert {a["name"] for a in r["artifacts"]} == {"mask", "probability"}
    assert len(r["input_stats"]["band_means"]) == 6 and r["input_stats"]["scale"] == 1e-4
    assert r["timing"]["infer_s"] > 0


def test_pixel_area_geographic_and_utm():
    from rasterio.crs import CRS
    from rasterio.transform import from_origin

    from terra_worker.raster import pixel_area_m2

    a = pixel_area_m2(CRS.from_epsg(4326), from_origin(79.0, 31.0, 0.0001, 0.0001), (10, 10))
    # 0.0001 deg at 31 N: ~11.1 m x 9.53 m
    assert 100 < a[0, 0] < 112
    u = pixel_area_m2(CRS.from_epsg(32644), from_origin(300000, 3400000, 10, 10), (5, 5))
    assert 99.5 < u[0, 0] < 100.5 and u[0, 0] != 100.0


def test_l2a_baseline_offset_rule():
    from terra_worker.raster import _baseline_ge

    assert _baseline_ge("04.00", "04.00") and _baseline_ge("05.10", "04.00") and not _baseline_ge("02.14", "04.00")


class _Out:
    def __init__(self, output):
        self.output = output


class _StubDetector:
    """Returns the Faster R-CNN output format of the official notebook: output[0] = {boxes, scores, labels}.
    Puts one box at the brightest 20x20 block of each tile, so tiling offsets and NMS can be checked."""

    def __call__(self, x):
        import torch

        img = x[0, 0]
        k = torch.nn.functional.avg_pool2d(img[None, None], 20, 1)[0, 0]
        idx = int(torch.argmax(k))
        y, xx = divmod(idx, k.shape[1])
        return _Out([{"boxes": torch.tensor([[xx, y, xx + 20, y + 20]], dtype=torch.float32),
                      "scores": torch.tensor([0.9]), "labels": torch.tensor([1])}])


class _StubDense:
    def __init__(self, regression=False):
        self.regression = regression
        self.seen = []

    def __call__(self, x):
        import torch

        self.seen.append(sorted(x) if isinstance(x, dict) else tuple(x.shape))
        ref = next(iter(x.values())) if isinstance(x, dict) else x
        b, _, h, w = ref.shape
        if self.regression:
            return _Out(torch.full((b, 1, h, w), 0.25))
        logits = torch.zeros(b, 2, h, w)
        logits[:, 1] = -5.0
        logits[:, 1, : h // 2] = 5.0  # top half positive
        return _Out(logits)


def _ctx(tmp_path, model, params=None, inputs=None):
    import threading

    from icurus_worker.capabilities import RunContext
    from icurus_worker.protocol import InputRef

    return RunContext(task_id="t", capability="c", inputs=[InputRef(**i) for i in (inputs or [
        {"kind": "lunar_tile_bundle", "source": {"type": "url", "url": "http://x/a.npy"}}])],
        params=params or {}, model=model, device="cpu", workdir=tmp_path, settings=None,
        cancel_event=threading.Event(), deadline=time.time() + 60, _progress=lambda f, m: None)


def test_lunar_crater_tiling_and_nms(tmp_path, monkeypatch):
    from terra_worker import lunarfm

    img = np.full((1, 400, 400), 60, np.float32)
    img[0, 300:320, 330:350] = 250  # one bright crater-like block seen by several tiles
    np.save(tmp_path / "a.npy", img[0].astype(np.uint8))
    monkeypatch.setattr(lunarfm, "fetch", lambda src, d: tmp_path / "a.npy")
    head = lunarfm.LunarHead("crater", task=type("T", (), {"model": _StubDetector()})(), info={"id": "stub"},
                             norm=lunarfm.HEADS["crater"]["norm"], modalities=["nac"], device="cpu")
    r = lunarfm._infer_crater(_ctx(tmp_path, head, {"pixel_scale_m": 1.0}))
    boxes = [d["box_px"] for d in r.raw["detections"]]
    assert any(abs(b[0] - 330) <= 1 and abs(b[1] - 300) <= 1 for b in boxes)  # tile offsets applied
    near = [b for b in boxes if abs(b[0] - 330) <= 1 and abs(b[1] - 300) <= 1]
    assert len(near) == 1  # duplicates from overlapping tiles removed by NMS
    m = {x["name"]: x["value"] for x in r.metrics}
    assert m["image_area"] == pytest.approx(0.16)
    assert r.raw["detections"][0]["diameter_m"] == pytest.approx(20.0)


def test_lunar_imp_dense_and_ice_multimodal(tmp_path, monkeypatch):
    from terra_worker import lunarfm

    np.save(tmp_path / "a.npy", np.full((300, 260), 0.03, np.float32))
    monkeypatch.setattr(lunarfm, "fetch", lambda src, d: tmp_path / "a.npy")
    net = _StubDense()
    head = lunarfm.LunarHead("imp", type("T", (), {"model": net})(), {"id": "stub"}, lunarfm.HEADS["imp"]["norm"],
                             ["nac"], "cpu")
    r = lunarfm._infer_imp(_ctx(tmp_path, head))
    assert net.seen[0] == (1, 1, 256, 256)  # tensor input, one NAC channel, 256 px tiles
    frac = {x["name"]: x["value"] for x in r.metrics}["imp_fraction"]
    assert 0.45 < frac < 0.75  # top half of each tile is positive in the stub
    assert (tmp_path / "mask.npy").exists()

    mods = lunarfm.HEADS["ice"]["norm"]["mean"]
    for k in mods:
        ch = 2 if k == "aspect" else 1
        np.save(tmp_path / f"{k}.npy", np.ones((ch, 256, 256), np.float32))
    monkeypatch.setattr(lunarfm, "fetch", lambda src, d: tmp_path / f"{src['url'].split('/')[-1]}")
    ice_net = _StubDense(regression=True)
    ice = lunarfm.LunarHead("ice", type("T", (), {"model": ice_net})(), {"id": "stub"}, lunarfm.HEADS["ice"]["norm"],
                            list(mods), "cpu")
    inputs = [{"kind": "gridded_field_2d", "name": k, "source": {"type": "url", "url": f"http://x/{k}.npy"}} for k in mods]
    r = lunarfm._infer_ice(_ctx(tmp_path, ice, inputs=inputs))
    assert ice_net.seen[0] == sorted(mods)  # dict input keyed by modality, as the backbone expects
    assert {x["name"]: x["value"] for x in r.metrics}["prospectivity_mean"] == pytest.approx(0.25)
    assert any("not measured ice" in w for w in r.warnings)
