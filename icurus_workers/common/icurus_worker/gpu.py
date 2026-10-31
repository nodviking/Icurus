"""GPU discovery and memory reporting. Works without torch installed (reports no GPUs)."""

from __future__ import annotations

import gc
from typing import Any


def _torch():
    try:
        import torch

        return torch
    except Exception:
        return None


def devices() -> list[dict[str, Any]]:
    torch = _torch()
    out: list[dict[str, Any]] = []
    if torch is None or not torch.cuda.is_available():
        return out
    for i in range(torch.cuda.device_count()):
        props = torch.cuda.get_device_properties(i)
        try:
            free, total = torch.cuda.mem_get_info(i)
        except Exception:
            free, total = None, props.total_memory
        out.append(
            {
                "index": i,
                "name": props.name,
                "compute_capability": f"{props.major}.{props.minor}",
                "bf16": props.major >= 8,
                "memory_total_mb": round(total / 2**20) if total else None,
                "memory_free_mb": round(free / 2**20) if free is not None else None,
                "memory_allocated_mb": round(torch.cuda.memory_allocated(i) / 2**20),
            }
        )
    return out


def count() -> int:
    torch = _torch()
    return torch.cuda.device_count() if torch is not None and torch.cuda.is_available() else 0


def pick(preferred: int, allow_cpu: bool) -> str:
    """Preferred GPU if present, else GPU 0, else CPU when the capability allows it."""
    n = count()
    if n > preferred:
        return f"cuda:{preferred}"
    if n > 0:
        return "cuda:0"
    if allow_cpu:
        return "cpu"
    from .errors import WorkerError

    raise WorkerError("model_not_loaded", "This capability needs a GPU and none is available on this worker.")


def free_memory() -> None:
    gc.collect()
    torch = _torch()
    if torch is not None and torch.cuda.is_available():
        torch.cuda.empty_cache()


def autocast_dtype(device: str):
    """fp16 on T4/P100 (no bf16), bf16 on Ampere and newer, None on CPU."""
    torch = _torch()
    if torch is None or not device.startswith("cuda"):
        return None
    idx = int(device.split(":")[1]) if ":" in device else 0
    major = torch.cuda.get_device_properties(idx).major
    return torch.bfloat16 if major >= 8 else torch.float16
