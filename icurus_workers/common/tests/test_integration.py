"""Integration: real uvicorn server thread + backend WorkerClient, pre-signed uploads, and every worker's
capability set in MODEL_MODE=mock (descriptors, mock results, self-test runner)."""

from __future__ import annotations

import asyncio
import hashlib
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
for sub in ("common", "terra", "helios", "cosmos"):
    sys.path.insert(0, str(ROOT / sub))

from icurus_worker.app import WorkerRuntime  # noqa: E402
from icurus_worker.capabilities import Capability, LocalArtifact, RawResult  # noqa: E402
from icurus_worker.client import WorkerClient, WorkerEndpoint  # noqa: E402
from icurus_worker.serve import start  # noqa: E402
from icurus_worker.settings import Settings  # noqa: E402

TOKEN, SECRET = "k" * 40, "z" * 64


class _PutStore(BaseHTTPRequestHandler):
    store: dict[str, tuple[bytes, str]] = {}

    def do_PUT(self):  # noqa: N802
        n = int(self.headers["Content-Length"])
        self.store[self.path] = (self.rfile.read(n), self.headers.get("Content-Type"))
        self.send_response(200)
        self.end_headers()

    def log_message(self, *a):
        pass


@pytest.fixture
def put_server():
    srv = HTTPServer(("127.0.0.1", 0), _PutStore)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def _cap():
    def infer(ctx):
        p = ctx.workdir / "mask.tif"
        p.write_bytes(b"II*\x00fake-tiff")
        r = RawResult(model={"id": "x"})
        r.artifacts.append(LocalArtifact("mask", p, "image/tiff"))
        return r.metric("water_area", 1.5, "km2")

    return Capability(id="model.test.upload", version="1.0.0", descriptor={}, model_key=None, load=None, infer=infer,
                      mock=infer, allow_cpu=True)


def test_live_server_client_and_presigned_upload(tmp_path, put_server):
    s = Settings(worker="terra", token=TOKEN, signing_secret=SECRET, root=tmp_path, idle_unload_s=0)
    s.validate()
    w = start(WorkerRuntime(s, [_cap()]), port=0 or 8765, log_level="warning")
    try:
        client = WorkerClient([WorkerEndpoint("terra", f"http://127.0.0.1:{w.port}", TOKEN, SECRET)])

        async def go():
            h = await client.health("terra")
            caps = await client.capabilities("terra")
            done = await client.run("terra", {
                "task_id": "up1", "capability": "model.test.upload", "deadline_s": 30,
                "outputs": [{"name": "mask", "put_url": f"{put_server}/exchange/up1/mask.tif?X-Amz-Signature=abc",
                             "key": "exchange/up1/mask.tif", "content_type": "image/tiff"}]})
            return h, caps, done

        h, caps, done = asyncio.run(go())
        assert h["worker"] == "terra" and h["state"] in {"ready", "degraded"}
        assert caps[0]["id"] == "model.test.upload"
        assert done["status"] == "succeeded"
        art = done["artifacts"][0]
        assert art["uploaded"] is True and art["key"] == "exchange/up1/mask.tif"
        body, ctype = _PutStore.store["/exchange/up1/mask.tif?X-Amz-Signature=abc"]
        assert ctype == "image/tiff" and hashlib.sha256(body).hexdigest() == art["sha256"]
        # wrong secret: the client sees 401, the worker serves nothing
        bad = WorkerClient([WorkerEndpoint("terra", f"http://127.0.0.1:{w.port}", TOKEN, "y" * 64)])
        assert asyncio.run(bad.health("terra", force=True)) is None
    finally:
        w.stop()


@pytest.mark.parametrize("worker", ["terra", "helios", "cosmos"])
def test_mock_mode_every_capability(tmp_path, worker, monkeypatch):
    mod = __import__(f"{worker}_worker")
    s = Settings(worker=worker, model_mode="mock", token=TOKEN, signing_secret=SECRET, root=tmp_path, idle_unload_s=0)
    s.validate()
    rt = mod.build_runtime(s)
    w = start(rt, port={"terra": 8771, "helios": 8772, "cosmos": 8773}[worker], log_level="warning")
    try:
        caps = w.call("GET", "/v1/capabilities").json()
        assert caps["mode"] == "mock" and len(caps["capabilities"]) >= 2
        for c in caps["capabilities"]:
            for key in ("id", "operation", "status", "host", "runnable", "unavailable_reason", "licence"):
                assert key in c, (c["id"], key)
        st = w.self_test(timeout_s=120)
        runnable = [c["id"] for c in caps["capabilities"] if c["runnable"]]
        assert runnable, caps
        for cid in runnable:
            res = st["results"][cid]
            assert res.get("passed") in (True, None), (cid, res)
        h = w.call("GET", "/v1/health").json()
        assert h["mode"] == "mock" and h["self_test"]["state"] == "done"
        # every mock task result says it is a mock
        any_id = runnable[0]
        task = [t for t in rt.tasks.tasks.values() if t.req.capability == any_id][0].public()
        assert task["mode"] == "mock" and task["warnings"][0].startswith("MOCK RESULT")
    finally:
        w.stop()
