"""Plumbing test for the Surya forecast adapter: the official easy_inference code path (dataset, signum-log
transform, rollout, inverse transform, NetCDF writer) on a TINY randomly initialised HelioSpectFormer with
synthetic 64 px frames. Shows the adapter wiring works; says nothing about Surya's skill."""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
import yaml

HERE = Path(__file__).parent
SURYA = Path(os.environ.get("SURYA_REPO", "/home/claude/ext/Surya"))
sys.path[:0] = [str(HERE.parent), str(HERE.parent.parent / "common")]
pytestmark = pytest.mark.skipif(not (SURYA / "surya").exists(), reason="Surya repository not cloned")

from fastapi.testclient import TestClient  # noqa: E402

from icurus_worker.app import WorkerRuntime, create_app  # noqa: E402
from icurus_worker.auth import sign  # noqa: E402
from icurus_worker.settings import Settings  # noqa: E402

TOKEN, SECRET = "t" * 32, "s" * 48
IMG = 64


def _assets(d: Path):
    from helios_worker.surya import CHANNELS

    d.mkdir(parents=True, exist_ok=True)
    sc = {c: {"base": "surya.datasets.transformations", "class": "StandardScaler", "epsilon": "1e-6", "mean": "0.5",
              "std": "1.0", "is_fitted": True, "min": "0", "max": "100", "sl_scale_factor": "1.0"} for c in CHANNELS}
    (d / "scalers.yaml").write_text(yaml.safe_dump(sc))
    cfg = {"model": {"img_size": IMG, "patch_size": 16, "embed_dim": 64, "depth": 2, "n_spectral_blocks": 1,
                     "num_heads": 4, "mlp_ratio": 2.0, "drop_rate": 0.0, "window_size": 2, "dp_rank": 2,
                     "learned_flow": False, "rpe": False, "ensemble": None, "finetune": False},
           "data": {"sdo_channels": CHANNELS, "time_delta_input_minutes": [-60, 0], "time_delta_target_minutes": 60,
                    "pooling": 1}}
    (d / "config.yaml").write_text(yaml.safe_dump(cfg))
    return d


def _frames(d: Path, t0: datetime, n: int) -> dict:
    import h5netcdf

    from helios_worker.surya import CHANNELS

    d.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(1)
    out = {}
    base = rng.random((13, IMG, IMG)).astype(np.float32) * 50 + 5
    for k in range(n):
        t = t0 + timedelta(hours=k)
        p = d / f"{t:%Y%m%d_%H%M}.nc"
        with h5netcdf.File(p, "w") as f:
            f.dimensions = {"y": IMG, "x": IMG}
            for i, c in enumerate(CHANNELS):
                v = f.create_variable(c, ("y", "x"), dtype="f4")
                v[...] = base[i] * (1 + 0.02 * k)
        out[t] = p
    return out


def test_surya_forecast_through_api(tmp_path, monkeypatch):
    import torch

    monkeypatch.setenv("SURYA_REPO", str(SURYA))
    from helios_worker import surya

    assets = _assets(tmp_path / "assets")
    t = datetime(2014, 1, 7, 16, 0)
    files = _frames(tmp_path / "frames", t - timedelta(hours=1), 4)  # 15:00 .. 18:00

    def model_file(repo, name, models_dir, **kw):
        if name.endswith(".pt"):
            p = assets / "random.pt"
            if not p.exists():
                torch.save(surya.easy().build_model(yaml.safe_load((assets / "config.yaml").read_text())).state_dict(), p)
            return p
        return assets / name

    monkeypatch.setattr(surya.hub, "model_file", model_file)
    monkeypatch.setattr(surya.hub, "model_info", lambda repo, w, extra=None: {"id": "RANDOM-TINY-TEST", **(extra or {})})
    monkeypatch.setattr(surya, "frame", lambda tt, s, ctx, required=True: files.get(tt.replace(tzinfo=None)))
    cap = next(c for c in surya.capabilities() if c.id == "model.surya.forecast_1h")
    cap.check, cap.allow_cpu = None, True
    s = Settings(worker="helios", token=TOKEN, signing_secret=SECRET, root=tmp_path / "w", idle_unload_s=0)
    s.validate()
    with TestClient(create_app(WorkerRuntime(s, [cap]))) as c:
        body = {"task_id": "sun1", "capability": cap.id, "deadline_s": 600,
                "inputs": [{"kind": "solar_image_cube", "source": {"type": "time", "time": "2014-01-07T16:00:00Z"}}],
                "params": {"rollout_steps": 2, "channels_out": ["aia171"], "preview_size": 32}}
        raw = json.dumps(body).encode()
        sub = c.post("/v1/tasks", content=raw, headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json",
                                                         **sign(SECRET, "POST", "/v1/tasks", raw)})
        assert sub.status_code == 202, sub.json()
        for _ in range(600):
            h = {"Authorization": f"Bearer {TOKEN}", **sign(SECRET, "GET", "/v1/tasks/sun1", b"")}
            r = c.get("/v1/tasks/sun1", headers=h).json()
            assert "status" in r, r
            if r["status"] in {"succeeded", "failed"}:
                break
            time.sleep(0.2)
    assert r["status"] == "succeeded", r["error"]
    ch = r["raw"]["channels"]["aia171"]
    assert [s["lead_h"] for s in ch["steps"]] == [1, 2, 3]
    assert ch["steps"][0]["rmse"] is not None and ch["steps"][1]["rmse"] is not None
    assert ch["steps"][2]["rmse"] is None  # 19:00 is not in the synthetic archive: forecast but not scored
    assert r["raw"]["input_times"] == ["2014-01-07T15:00Z", "2014-01-07T16:00Z"]
    m = {x["name"]: x["value"] for x in r["metrics"]}
    assert m["lead_time"] == 3 and m["observed_steps"] == 2
    art = {a["name"] for a in r["artifacts"]}
    assert art == {"forecast_aia171"}  # the full-resolution NetCDF is dropped unless requested
    npz = np.load(s.work_dir / "sun1" / "forecast_aia171.npz")
    assert npz["forecast"].shape == (3, 32, 32)


def test_flare_batch_and_label_lookup(tmp_path, monkeypatch):
    """The flare adapter builds the batch with the repo's InputOnlyRolloutDataset (same transform as
    SolarFlareDataset) and joins the GOES truth label; the head is a stub returning a fixed logit."""
    import threading

    import pandas as pd
    import torch

    monkeypatch.setenv("SURYA_REPO", str(SURYA))
    from helios_worker import surya
    from icurus_worker.capabilities import RunContext
    from icurus_worker.protocol import InputRef

    assets = _assets(tmp_path / "assets")
    t = datetime(2024, 5, 10, 6, 0)
    files = _frames(tmp_path / "frames", t - timedelta(hours=1), 2)
    monkeypatch.setattr(surya, "frame", lambda tt, s, ctx, required=True: files[tt.replace(tzinfo=None)])
    seen = {}

    def head(batch):
        seen.update({k: tuple(v.shape) for k, v in batch.items()})
        return torch.tensor([2.0])

    labels = pd.DataFrame({"timestamp": pd.to_datetime(["2024-05-10 06:00:00"], utc=True), "max_goes_class": ["X5.8"],
                           "cumulative_index": [812.0], "label_max": [1], "label_cum": [1], "split": ["test"]})
    scalers = surya.easy().build_scalers(info=yaml.safe_load((assets / "scalers.yaml").read_text()))
    m = surya.SuryaFlare(head, {"data": {"channels": surya.CHANNELS, "pooling": 1}}, scalers, torch.device("cpu"),
                         torch.float32, labels.set_index("timestamp"), {"id": "stub"})
    ctx = RunContext("f", "model.surya.flare_probability",
                     [InputRef(kind="solar_image_cube", source={"type": "time", "time": "2024-05-10T06:00:00Z"})],
                     {}, m, "cpu", tmp_path, None, threading.Event(), time.time() + 60, lambda f, s: None)
    r = surya.infer_flare(ctx)
    assert seen["ts"] == (1, 13, 2, IMG, IMG) and seen["time_delta_input"] == (1, 2)
    assert r.raw["probability"] == pytest.approx(float(torch.sigmoid(torch.tensor(2.0))))
    assert r.raw["observed"]["max_goes_class_24h"] == "X5.8" and r.raw["observed"]["split"] == "test"


def test_flare_module_imports():
    """The repo's flare inference module (and its finetune/peft/wandb imports) loads on this stack."""
    os.environ["SURYA_REPO"] = str(SURYA)
    from helios_worker import surya

    mod = surya._flare_module()
    assert callable(mod.load_model)
