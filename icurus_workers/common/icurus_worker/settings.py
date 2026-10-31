"""Worker settings. Secrets come from Kaggle Secrets when running on Kaggle, else the environment.

Nothing secret is ever hardcoded: a worker without a token and a signing secret refuses to start in
real deployments (``ICURUS_WORKER_ALLOW_INSECURE=1`` exists only for local tests).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _kaggle_secret(name: str) -> str | None:
    try:  # only importable inside a Kaggle kernel
        from kaggle_secrets import UserSecretsClient  # type: ignore

        return UserSecretsClient().get_secret(name)
    except Exception:
        return None


def secret(name: str, default: str | None = None) -> str | None:
    """Environment first (lets a notebook cell override), then Kaggle Secrets."""
    value = os.environ.get(name)
    if value:
        return value
    value = _kaggle_secret(name)
    return value if value else default


def _flag(name: str, default: bool = False) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


def _default_root() -> Path:
    return Path("/kaggle/working") if Path("/kaggle/working").exists() else Path.cwd() / ".worker"


@dataclass
class Settings:
    worker: str
    model_mode: str = "real"  # real | mock
    token: str | None = None
    signing_secret: str | None = None
    allow_insecure: bool = False
    max_clock_skew_s: int = 60
    idle_unload_s: int = 900
    root: Path = field(default_factory=_default_root)
    hf_token: str | None = None
    task_retention_s: int = 6 * 3600
    max_inline_bytes: int = 256 * 1024

    @property
    def models_dir(self) -> Path:
        return self.root / "models"

    @property
    def work_dir(self) -> Path:
        return self.root / "tasks"

    @property
    def mock(self) -> bool:
        return self.model_mode == "mock"

    @classmethod
    def from_env(cls, worker: str) -> "Settings":
        mode = (os.environ.get("MODEL_MODE") or "real").strip().lower()
        if mode not in {"real", "mock"}:
            raise ValueError(f"MODEL_MODE must be 'real' or 'mock', got {mode!r}")
        s = cls(
            worker=worker,
            model_mode=mode,
            token=secret("ICURUS_WORKER_TOKEN"),
            signing_secret=secret("ICURUS_WORKER_SECRET"),
            allow_insecure=_flag("ICURUS_WORKER_ALLOW_INSECURE"),
            idle_unload_s=int(os.environ.get("ICURUS_IDLE_UNLOAD_S", "900")),
            hf_token=secret("HF_TOKEN"),
        )
        if root := os.environ.get("ICURUS_WORKER_ROOT"):
            s.root = Path(root)
        s.validate()
        return s

    def validate(self) -> None:
        if not self.allow_insecure and (not self.token or not self.signing_secret):
            raise RuntimeError(
                "ICURUS_WORKER_TOKEN and ICURUS_WORKER_SECRET must be set (Kaggle Secrets or environment). "
                "The worker will not serve unauthenticated requests through a public tunnel."
            )
        if self.token and len(self.token) < 24:
            raise RuntimeError("ICURUS_WORKER_TOKEN must be at least 24 characters")
        if self.signing_secret and len(self.signing_secret) < 32:
            raise RuntimeError("ICURUS_WORKER_SECRET must be at least 32 characters")
        for d in (self.models_dir, self.work_dir):
            d.mkdir(parents=True, exist_ok=True)
        if self.hf_token:
            os.environ.setdefault("HF_TOKEN", self.hf_token)
