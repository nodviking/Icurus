"""Protocol tests: auth, idempotency, async execution, cancel, deadline, unload, errors, mock mode."""

from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

from icurus_worker.app import WorkerRuntime, create_app
from icurus_worker.auth import sign
from icurus_worker.capabilities import Capability, RawResult, RunContext
from icurus_worker.settings import Settings

TOKEN = "t" * 32
SECRET = "s" * 48


def slow_infer(ctx: RunContext) -> RawResult:
    steps = int(ctx.param("steps", 3))
    for i in range(steps):
        ctx.progress(i / steps, f"step {i}")
        time.sleep(float(ctx.param("sleep", 0.05)))
    if ctx.param("fail"):
        raise ValueError("boom")
    p = ctx.workdir / "out.txt"
    p.write_text("hello")
    from icurus_worker.capabilities import LocalArtifact

    r = RawResult(raw={"echo": ctx.params}, model={"id": "dummy", "revision": "0"})
    r.metric("answer", 42, "1")
    r.artifacts.append(LocalArtifact("out", p, "text/plain"))
    return r


def mock_infer(ctx: RunContext) -> RawResult:
    return RawResult(raw={"mock": True}).metric("answer", 0, "1")


def make(tmp_path, mode="real", token=TOKEN, secret=SECRET, unavailable=False):
    s = Settings(worker="test", model_mode=mode, token=token, signing_secret=secret, root=tmp_path, idle_unload_s=0)
    s.validate()
    loads = []
    cap = Capability(
        id="model.test.echo", version="1.0.0", descriptor={"operation": "detect"}, model_key="dummy",
        load=lambda device, st: loads.append(device) or {"weights": 1}, infer=slow_infer, mock=mock_infer,
        allow_cpu=True, check=(lambda: ("missing", "needs a checkpoint")) if unavailable else None,
    )
    rt = WorkerRuntime(s, [cap])
    return rt, loads


def signed(client, method, path, body=None, secret=SECRET, token=TOKEN, ts=None):
    raw = b"" if body is None else json.dumps(body).encode()
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {token}",
               **sign(secret, method, path, raw, ts)}
    return client.request(method, path, content=raw, headers=headers)


def wait(client, tid, timeout=10):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = signed(client, "GET", f"/v1/tasks/{tid}").json()
        if r["status"] in {"succeeded", "failed", "cancelled"}:
            return r
        time.sleep(0.05)
    raise AssertionError("task did not finish")


def task(tid="tk_1", **params):
    return {"task_id": tid, "capability": "model.test.echo", "params": params, "deadline_s": 30}


def test_auth_required(tmp_path):
    rt, _ = make(tmp_path)
    with TestClient(create_app(rt)) as c:
        assert c.get("/v1/health").status_code == 401
        assert c.get("/v1/health").json()["error"]["code"] == "unauthorized"
        r = c.get("/v1/health", headers={"Authorization": f"Bearer {TOKEN}"})
        assert r.status_code == 401 and r.json()["error"]["code"] == "bad_signature"
        assert signed(c, "GET", "/v1/health", secret="x" * 40).json()["error"]["code"] == "bad_signature"
        assert signed(c, "GET", "/v1/health", ts=int(time.time()) - 120).json()["error"]["code"] == "stale_request"
        assert signed(c, "GET", "/v1/health").status_code == 200
        # body is part of the signature: tampering is detected
        raw = json.dumps(task()).encode()
        h = {"Authorization": f"Bearer {TOKEN}", **sign(SECRET, "POST", "/v1/tasks", raw)}
        r = c.post("/v1/tasks", content=json.dumps(task(steps=99)).encode(), headers=h)
        assert r.json()["error"]["code"] == "bad_signature"


def test_only_v1_served(tmp_path):
    rt, _ = make(tmp_path)
    with TestClient(create_app(rt)) as c:
        for p in ("/docs", "/openapi.json", "/", "/files"):
            assert c.get(p).status_code == 404
        assert signed(c, "GET", "/v1/nope").json()["error"]["code"] == "not_found"


def test_task_lifecycle_and_idempotency(tmp_path):
    rt, loads = make(tmp_path)
    with TestClient(create_app(rt)) as c:
        r = signed(c, "POST", "/v1/tasks", task())
        assert r.status_code == 202
        assert r.json()["status"] in {"queued", "running"}
        again = signed(c, "POST", "/v1/tasks", task())
        assert again.status_code == 200 and again.json()["task_id"] == "tk_1"
        done = wait(c, "tk_1")
        assert done["status"] == "succeeded" and done["mode"] == "real"
        assert done["metrics"] == [{"name": "answer", "value": 42, "unit": "1"}]
        assert done["artifacts"][0]["uploaded"] is False and done["artifacts"][0]["key"].startswith("local:")
        assert set(done["timing"]) >= {"queued_s", "load_s", "infer_s", "io_s"}
        # different body under the same id is a conflict
        assert signed(c, "POST", "/v1/tasks", task(steps=5)).json()["error"]["code"] == "conflict"
        # second task reuses the loaded model
        wait(c, signed(c, "POST", "/v1/tasks", task("tk_2")).json()["task_id"])
        assert loads == ["cpu"]
        h = signed(c, "GET", "/v1/health").json()
        assert h["loaded_models"][0]["id"] == "dummy" and h["state"] == "ready"


def test_validation_and_unknown(tmp_path):
    rt, _ = make(tmp_path)
    with TestClient(create_app(rt)) as c:
        r = signed(c, "POST", "/v1/tasks", {"task_id": "bad id!", "capability": "x"})
        assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_input"
        r = signed(c, "POST", "/v1/tasks", {"task_id": "a", "capability": "model.nope"})
        assert r.status_code == 404 and r.json()["error"]["code"] == "unknown_capability"
        assert signed(c, "GET", "/v1/tasks/zzz").json()["error"]["code"] == "not_found"


def test_failure_is_reported(tmp_path):
    rt, _ = make(tmp_path)
    with TestClient(create_app(rt)) as c:
        signed(c, "POST", "/v1/tasks", task("tk_f", fail=True))
        r = wait(c, "tk_f")
        assert r["status"] == "failed" and r["error"]["code"] == "internal" and "boom" in r["error"]["message"]


def test_cancel_running_and_queued(tmp_path):
    rt, _ = make(tmp_path)
    with TestClient(create_app(rt)) as c:
        signed(c, "POST", "/v1/tasks", task("tk_a", steps=200, sleep=0.05))
        signed(c, "POST", "/v1/tasks", task("tk_b", steps=2))
        time.sleep(0.3)
        q = signed(c, "POST", "/v1/tasks/tk_b/cancel").json()
        assert q["status"] == "cancelled"
        r = signed(c, "POST", "/v1/tasks/tk_a/cancel").json()
        assert r["cancel_requested"] is True
        assert wait(c, "tk_a")["status"] == "cancelled"
        assert signed(c, "POST", "/v1/tasks/tk_a/cancel").json()["error"]["code"] == "conflict"


def test_deadline(tmp_path):
    rt, _ = make(tmp_path)
    with TestClient(create_app(rt)) as c:
        body = task("tk_d", steps=100, sleep=0.05)
        body["deadline_s"] = 1
        signed(c, "POST", "/v1/tasks", body)
        r = wait(c, "tk_d")
        assert r["status"] == "failed" and r["error"]["code"] == "deadline_exceeded"


def test_unload(tmp_path):
    rt, _ = make(tmp_path)
    with TestClient(create_app(rt)) as c:
        wait(c, signed(c, "POST", "/v1/tasks", task()).json()["task_id"])
        r = signed(c, "POST", "/v1/models/dummy/unload").json()
        assert r["unloaded"] is True
        assert signed(c, "GET", "/v1/health").json()["loaded_models"] == []
        assert signed(c, "POST", "/v1/models/other/unload").json()["error"]["code"] == "not_found"


def test_unavailable_capability(tmp_path):
    rt, _ = make(tmp_path, unavailable=True)
    with TestClient(create_app(rt)) as c:
        caps = signed(c, "GET", "/v1/capabilities").json()["capabilities"]
        assert caps[0]["runnable"] is False and caps[0]["unavailable_reason"] == "needs a checkpoint"
        r = signed(c, "POST", "/v1/tasks", task())
        assert r.status_code == 409 and r.json()["error"]["code"] == "capability_unavailable"


def test_mock_mode_is_labelled(tmp_path):
    rt, loads = make(tmp_path, mode="mock")
    with TestClient(create_app(rt)) as c:
        caps = signed(c, "GET", "/v1/capabilities").json()
        assert caps["mode"] == "mock" and caps["capabilities"][0]["mode"] == "mock"
        signed(c, "POST", "/v1/tasks", task())
        r = wait(c, "tk_1")
        assert r["mode"] == "mock" and r["warnings"][0].startswith("MOCK RESULT")
        assert loads == []  # no model was loaded


def test_settings_refuse_missing_secrets(tmp_path, monkeypatch):
    for k in ("ICURUS_WORKER_TOKEN", "ICURUS_WORKER_SECRET", "ICURUS_WORKER_ALLOW_INSECURE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("ICURUS_WORKER_ROOT", str(tmp_path))
    with pytest.raises(RuntimeError):
        Settings.from_env("terra")
    monkeypatch.setenv("ICURUS_WORKER_TOKEN", "short")
    monkeypatch.setenv("ICURUS_WORKER_SECRET", "x" * 40)
    with pytest.raises(RuntimeError):
        Settings.from_env("terra")
