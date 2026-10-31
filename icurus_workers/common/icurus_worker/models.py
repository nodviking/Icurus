"""Lazy model registry: load on first use, keep while used, unload after idle (ICU-BE-003 Section 11.5)."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any, Callable

from . import gpu
from .errors import WorkerError

log = logging.getLogger("icurus_worker.models")


@dataclass
class Loaded:
    key: str
    obj: Any
    device: str
    loaded_at: float
    last_used: float
    load_s: float


class LazyRegistry:
    def __init__(self, idle_unload_s: int = 900):
        self.idle_unload_s = idle_unload_s
        self._loaded: dict[str, Loaded] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._reaper: asyncio.Task | None = None

    def _lock(self, key: str) -> asyncio.Lock:
        return self._locks.setdefault(key, asyncio.Lock())

    async def get(self, key: str, loader: Callable[[str, Any], Any], device: str, ctx: Any = None) -> tuple[Any, float]:
        """Return (model, seconds spent loading). A model loaded on another device is moved by reloading."""
        async with self._lock(key):
            entry = self._loaded.get(key)
            if entry is not None and entry.device != device:
                await self._unload_locked(key)
                entry = None
            if entry is not None:
                entry.last_used = time.time()
                return entry.obj, 0.0
            t0 = time.perf_counter()
            log.info("loading model %s on %s", key, device)
            obj = await asyncio.to_thread(loader, device, ctx)
            dt = time.perf_counter() - t0
            now = time.time()
            self._loaded[key] = Loaded(key, obj, device, now, now, dt)
            return obj, dt

    def touch(self, key: str) -> None:
        if key in self._loaded:
            self._loaded[key].last_used = time.time()

    async def unload(self, key: str) -> bool:
        if key not in self._loaded and key not in self._locks:
            raise WorkerError("not_found", f"Model {key!r} is not known on this worker.")
        async with self._lock(key):
            return await self._unload_locked(key)

    async def _unload_locked(self, key: str) -> bool:
        entry = self._loaded.pop(key, None)
        if entry is None:
            return False
        obj = entry.obj
        closer = getattr(obj, "close", None)
        if callable(closer):
            try:
                closer()
            except Exception:  # pragma: no cover
                log.exception("close() of %s failed", key)
        del obj, entry
        gpu.free_memory()
        log.info("unloaded model %s", key)
        return True

    def device_of(self, key: str) -> str | None:
        e = self._loaded.get(key)
        return e.device if e else None

    def state(self) -> list[dict[str, Any]]:
        now = time.time()
        return [
            {"id": e.key, "device": e.device, "loaded_s_ago": round(now - e.loaded_at), "idle_s": round(now - e.last_used),
             "load_s": round(e.load_s, 1)}
            for e in self._loaded.values()
        ]

    def start_reaper(self, busy: Callable[[str], bool]) -> None:
        async def reap():
            while True:
                await asyncio.sleep(30)
                now = time.time()
                for key, e in list(self._loaded.items()):
                    if now - e.last_used > self.idle_unload_s and not busy(key):
                        try:
                            await self.unload(key)
                        except Exception:  # pragma: no cover
                            log.exception("idle unload of %s failed", key)

        if self.idle_unload_s > 0 and self._reaper is None:
            self._reaper = asyncio.get_running_loop().create_task(reap())
