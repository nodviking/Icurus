"""Worker Cosmos: Zoobot 2.0 (GPU 0) and SeisBench PhaseNet / EQTransformer (GPU 1). All run on CPU too."""

from __future__ import annotations

from icurus_worker.app import WorkerRuntime
from icurus_worker.settings import Settings


def capabilities():
    from . import seis_adapter, zoobot_adapter

    return zoobot_adapter.capabilities() + seis_adapter.capabilities()


def build_runtime(settings: Settings | None = None) -> WorkerRuntime:
    return WorkerRuntime(settings or Settings.from_env("cosmos"), capabilities())
