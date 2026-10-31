"""Worker Terra: Prithvi-EO-2.0 flood and burn-scar heads (GPU 0) and NASA-IBM Lunar FM heads (GPU 1)."""

from __future__ import annotations

from icurus_worker.app import WorkerRuntime
from icurus_worker.settings import Settings


def capabilities():
    from . import lunarfm, prithvi

    return prithvi.capabilities() + lunarfm.capabilities()


def build_runtime(settings: Settings | None = None) -> WorkerRuntime:
    return WorkerRuntime(settings or Settings.from_env("terra"), capabilities())
