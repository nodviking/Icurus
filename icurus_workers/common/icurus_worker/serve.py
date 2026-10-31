"""Start a worker inside a Kaggle notebook: uvicorn on port 8000 in a background thread, then the ngrok
tunnel on the account's static development domain (ICU-BE-003 Sections 7.2 and 11.6)."""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from typing import Any

import httpx

from .app import WorkerRuntime, create_app
from .auth import sign
from .selftest import run_self_test
from .settings import secret

log = logging.getLogger("icurus_worker.serve")


class RunningWorker:
    def __init__(self, runtime: WorkerRuntime, server: Any, thread: threading.Thread, port: int):
        self.runtime = runtime
        self.server = server
        self.thread = thread
        self.port = port
        self.public_url: str | None = None
        self._tunnel = None

    @property
    def loop(self) -> asyncio.AbstractEventLoop:
        return self.server._icurus_loop  # set in _serve

    def call(self, method: str, path: str, json_body: Any = None, base: str | None = None) -> httpx.Response:
        """Signed request to this worker (local by default), used by notebook cells and tests."""
        import json as _json

        body = b"" if json_body is None else _json.dumps(json_body).encode()
        s = self.runtime.settings
        headers = {"Content-Type": "application/json", "ngrok-skip-browser-warning": "1",
                   "User-Agent": "icurus-notebook/1.0"}
        if s.token:
            headers["Authorization"] = f"Bearer {s.token}"
        if s.signing_secret:
            headers.update(sign(s.signing_secret, method, path, body))
        return httpx.request(method, (base or f"http://127.0.0.1:{self.port}") + path, content=body,
                             headers=headers, timeout=60)

    def self_test(self, only: list[str] | None = None, wait: bool = True, timeout_s: float = 3600) -> dict:
        fut = asyncio.run_coroutine_threadsafe(run_self_test(self.runtime, only=only), self.loop)
        return fut.result(timeout=timeout_s) if wait else {"state": "running"}

    def open_tunnel(self, domain: str | None = None) -> str:
        from pyngrok import conf, ngrok

        token = secret("NGROK_AUTHTOKEN")
        if not token:
            raise RuntimeError("NGROK_AUTHTOKEN is not set (add it as a Kaggle Secret).")
        domain = domain or secret("NGROK_DOMAIN")
        cfg = conf.get_default()
        cfg.auth_token = token
        options: dict[str, Any] = {}
        if getattr(cfg, "config_version", "2") == "3":  # pyngrok >= 8: agent v3 endpoints
            if domain:
                options["url"] = f"https://{domain.removeprefix('https://')}"
        else:  # pyngrok 7.x: v2 tunnels
            options["bind_tls"] = True
            if domain:
                options["domain"] = domain.removeprefix("https://")
        self._tunnel = ngrok.connect(addr=str(self.port), proto="http", **options)
        self.public_url = self._tunnel.public_url
        return self.public_url

    def stop(self) -> None:
        if self._tunnel is not None:
            from pyngrok import ngrok

            ngrok.disconnect(self._tunnel.public_url)
        self.server.should_exit = True
        self.thread.join(timeout=10)


def start(runtime: WorkerRuntime, port: int | None = None, log_level: str = "info") -> RunningWorker:
    import uvicorn

    port = port or int(os.environ.get("ICURUS_WORKER_PORT", "8000"))
    app = create_app(runtime)
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level=log_level, access_log=False)
    server = uvicorn.Server(config)

    def _serve():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        server._icurus_loop = loop
        loop.run_until_complete(server.serve())

    thread = threading.Thread(target=_serve, name=f"icurus-{runtime.settings.worker}", daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.1)
    if not server.started:
        raise RuntimeError("uvicorn did not start; see the log above")
    return RunningWorker(runtime, server, thread, port)
