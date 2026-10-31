"""One error body for every response, the same as the backend: {"error": {"code", "message", "detail"}}.

Codes from ICU-BE-003 Section 11.2 plus the protocol's own (unauthorized, not_found, conflict ...).
"""

from __future__ import annotations

from typing import Any

# code -> HTTP status used when the error ends a request (task errors are reported in the task body)
CODES: dict[str, int] = {
    "unauthorized": 401,
    "bad_signature": 401,
    "stale_request": 401,
    "not_found": 404,
    "unknown_capability": 404,
    "capability_unavailable": 409,
    "conflict": 409,
    "invalid_input": 422,
    "input_unavailable": 424,
    "model_not_loaded": 503,
    "out_of_memory": 507,
    "deadline_exceeded": 504,
    "cancelled": 409,
    "internal": 500,
}


class WorkerError(Exception):
    def __init__(self, code: str, message: str, detail: Any = None, status: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail
        self.status = status or CODES.get(code, 500)

    def body(self) -> dict[str, Any]:
        return {"error": {"code": self.code, "message": self.message, "detail": self.detail}}


def invalid(message: str, detail: Any = None) -> WorkerError:
    return WorkerError("invalid_input", message, detail)


def unavailable_input(message: str, detail: Any = None) -> WorkerError:
    return WorkerError("input_unavailable", message, detail)


def from_exception(exc: BaseException) -> WorkerError:
    """Map library exceptions to protocol codes; never leak a stack trace to the caller."""
    if isinstance(exc, WorkerError):
        return exc
    name = type(exc).__name__
    text = str(exc)
    if "OutOfMemory" in name or "out of memory" in text.lower():
        return WorkerError("out_of_memory", "The GPU ran out of memory for this input.", {"exception": name})
    if isinstance(exc, TimeoutError):
        return WorkerError("deadline_exceeded", "The task did not finish before its deadline.")
    return WorkerError("internal", f"{name}: {text[:500]}", {"exception": name})
