"""One error shape for every response: {"error": {"code", "message", "detail"}}, plus x-trace-id (NF-11)."""

from typing import Any


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, detail: Any = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.detail = detail


def not_found(what: str = "This") -> ApiError:
    return ApiError(404, "not_found", f"{what} does not exist.")


def forbidden(message: str = "You do not have access to this.") -> ApiError:
    return ApiError(403, "no_access", message)


def unauthorized() -> ApiError:
    return ApiError(401, "signed_out", "Sign in to continue.")
