"""Model weights from Hugging Face, downloaded once into /kaggle/working/models with a recorded revision
and sha256 (ICU-BE-003 Section 11.6 step 3)."""

from __future__ import annotations

import fnmatch
import json
import logging
from pathlib import Path
from typing import Any

from .io import sha256_file

log = logging.getLogger("icurus_worker.hub")


def _api():
    from huggingface_hub import HfApi

    return HfApi()


def model_file(repo: str, filename: str, models_dir: Path, repo_type: str = "model", revision: str | None = None) -> Path:
    from huggingface_hub import hf_hub_download

    local_dir = models_dir / repo.replace("/", "__")
    return Path(hf_hub_download(repo_id=repo, filename=filename, repo_type=repo_type, revision=revision,
                                local_dir=str(local_dir)))


def list_files(repo: str, repo_type: str = "model", pattern: str = "*") -> list[str]:
    return [f for f in _api().list_repo_files(repo, repo_type=repo_type) if fnmatch.fnmatch(f, pattern)]


def resolve(repo: str, candidates: list[str], pattern: str, repo_type: str = "model") -> str:
    """First of ``candidates`` that exists in the repo, else the first file matching ``pattern``.
    Model cards and notebooks sometimes disagree on file names; the repo listing decides."""
    files = _api().list_repo_files(repo, repo_type=repo_type)
    for c in candidates:
        if c in files:
            return c
    matches = sorted(f for f in files if fnmatch.fnmatch(f, pattern))
    if not matches:
        raise FileNotFoundError(f"No file matching {pattern!r} in {repo}; files: {files[:30]}")
    return matches[0]


def revision(repo: str, repo_type: str = "model") -> str | None:
    try:
        info = _api().repo_info(repo, repo_type=repo_type)
        return getattr(info, "sha", None)
    except Exception:  # offline or rate-limited: the hash still identifies the weights
        return None


def fingerprint(path: Path) -> str:
    """sha256 of a weights file, cached beside it (hashing 1-2 GB takes ~10 s)."""
    cache = path.with_name(path.name + ".sha256.json")
    stat = path.stat()
    if cache.exists():
        try:
            d = json.loads(cache.read_text())
            if d.get("size") == stat.st_size and d.get("mtime") == int(stat.st_mtime):
                return d["sha256"]
        except Exception:
            pass
    h = sha256_file(path)
    try:
        cache.write_text(json.dumps({"size": stat.st_size, "mtime": int(stat.st_mtime), "sha256": h}))
    except OSError:
        pass
    return h


def model_info(repo: str, weights: Path, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"id": repo, "file": weights.name, "revision": revision(repo), "sha256": fingerprint(weights), **(extra or {})}


def hf_available(repo: str) -> tuple[str, str | None]:
    """Availability check used by /v1/capabilities: is the package importable and the repo reachable?"""
    try:
        import huggingface_hub  # noqa: F401
    except ImportError:
        return ("missing", "huggingface_hub is not installed")
    return ("ok", None)
