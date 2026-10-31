"""Engine errors carry a code from the error taxonomy (ICU-IA-001 §15) and a recovery action, so
a failed run says what happened in plain words and what to do next (ICU-VIS-001 §5.4)."""


class EngineError(Exception):
    def __init__(self, code: str, message: str, recovery: str | None = None, retry_after: int | None = None, step: str | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.recovery = recovery
        self.retry_after = retry_after
        self.step = step

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "recovery": self.recovery, "retry_after": self.retry_after, "step": self.step}


class Cancelled(Exception):
    """A cancelled run produces no Result (ICU-VIS-001 §5.4)."""
