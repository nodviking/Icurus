"""Worker Helios: Surya-1.0 one-hour forecast (GPU 0) and the official >= M1.0 flare head (GPU 1)."""

from __future__ import annotations

from icurus_worker.app import WorkerRuntime
from icurus_worker.settings import Settings


def capabilities():
    from . import surya

    return surya.capabilities()


def build_runtime(settings: Settings | None = None) -> WorkerRuntime:
    return WorkerRuntime(settings or Settings.from_env("helios"), capabilities())
