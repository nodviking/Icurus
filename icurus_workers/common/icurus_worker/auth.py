"""Request authentication (ICU-BE-003 Section 11.3).

Every request carries
    Authorization: Bearer <worker token>
    X-ICURUS-Timestamp: <unix seconds>
    X-ICURUS-Signature: hex(HMAC-SHA256(secret, canonical))
with canonical = METHOD "\\n" PATH[?QUERY] "\\n" TIMESTAMP "\\n" hex(SHA256(body)).
Timestamps older (or newer) than 60 s are rejected. The backend client in ``client.py`` signs with
the same function, so the two sides cannot drift.
"""

from __future__ import annotations

import hashlib
import hmac
import time

from .errors import WorkerError

TS_HEADER = "X-ICURUS-Timestamp"
SIG_HEADER = "X-ICURUS-Signature"


def canonical(method: str, path: str, timestamp: str, body: bytes) -> bytes:
    return "\n".join([method.upper(), path, timestamp, hashlib.sha256(body).hexdigest()]).encode()


def sign(secret: str, method: str, path: str, body: bytes, timestamp: int | None = None) -> dict[str, str]:
    ts = str(int(time.time()) if timestamp is None else int(timestamp))
    mac = hmac.new(secret.encode(), canonical(method, path, ts, body), hashlib.sha256).hexdigest()
    return {TS_HEADER: ts, SIG_HEADER: mac}


def verify(
    *,
    token: str | None,
    secret: str | None,
    authorization: str | None,
    timestamp: str | None,
    signature: str | None,
    method: str,
    path: str,
    body: bytes,
    max_skew_s: int = 60,
    now: float | None = None,
) -> None:
    if token is None and secret is None:  # insecure local-test mode, refused by Settings otherwise
        return
    if token is not None:
        expected = f"Bearer {token}"
        if not authorization or not hmac.compare_digest(authorization.strip(), expected):
            raise WorkerError("unauthorized", "Missing or wrong worker token.")
    if secret is not None:
        if not timestamp or not signature:
            raise WorkerError("bad_signature", f"Requests must carry {TS_HEADER} and {SIG_HEADER}.")
        try:
            ts = int(timestamp)
        except ValueError as exc:
            raise WorkerError("bad_signature", "Timestamp must be unix seconds.") from exc
        current = time.time() if now is None else now
        if abs(current - ts) > max_skew_s:
            raise WorkerError("stale_request", f"Request timestamp is more than {max_skew_s} s from the worker clock.",
                              {"worker_time": int(current), "request_time": ts})
        mac = hmac.new(secret.encode(), canonical(method, path, timestamp, body), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(mac, signature.strip().lower()):
            raise WorkerError("bad_signature", "Request signature does not match.")
