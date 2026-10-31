"""One HTTP client per source with the ICURUS user agent (spec p. 46). Tests replace the transport
with recorded fixtures (`set_transport`), so no test reaches the network."""

from __future__ import annotations

import httpx

from icurus.core.config import settings

_transport: httpx.AsyncBaseTransport | None = None


def set_transport(t: httpx.AsyncBaseTransport | None) -> None:
    global _transport
    _transport = t


def client(timeout: float = 20) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=timeout, transport=_transport, headers={"User-Agent": settings().user_agent}, follow_redirects=True)
