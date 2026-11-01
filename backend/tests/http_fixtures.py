"""Recorded HTTP responses for connector and resolver tests: requests are matched by host and
path (and optionally a query value) to files under tests/fixtures/http. No test reaches the
network; an unmatched request fails loudly."""

from __future__ import annotations

from pathlib import Path

import httpx

FIX = Path(__file__).parent / "fixtures" / "http"


class Routes:
    def __init__(self) -> None:
        self.routes: list[tuple[str, str, dict[str, str], int, bytes, str]] = []
        self.seen: list[httpx.Request] = []

    def add(self, host: str, path: str, file: str | None = None, *, query: dict[str, str] | None = None, status: int = 200, body: bytes | str | None = None, content_type: str = "application/json") -> Routes:
        data = (FIX / file).read_bytes() if file else (body.encode() if isinstance(body, str) else body or b"")
        self.routes.append((host, path, query or {}, status, data, content_type))
        return self

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        for host, path, query, status, data, ct in self.routes:
            if request.url.host == host and request.url.path == path and all(request.url.params.get(k) == v for k, v in query.items()):
                return httpx.Response(status, content=data, headers={"content-type": ct})
        raise AssertionError(f"no fixture for {request.url}")

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)
