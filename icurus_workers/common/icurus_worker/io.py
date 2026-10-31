"""Fetching inputs by reference and uploading outputs through pre-signed URLs (decision D05).

Bytes travel worker <-> public archive and worker -> exchange bucket, never through the tunnel.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
import urllib.parse
from pathlib import Path
from typing import Any

import httpx

from .errors import WorkerError, invalid, unavailable_input

log = logging.getLogger("icurus_worker.io")
USER_AGENT = "icurus-worker/1.0 (+https://github.com/; research use)"
MAX_DOWNLOAD_BYTES = int(os.environ.get("ICURUS_MAX_DOWNLOAD_MB", "4096")) * 2**20


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_name(url: str) -> str:
    name = Path(urllib.parse.urlparse(url).path).name or "download"
    return "".join(c if c.isalnum() or c in "._-" else "_" for c in name)[:120]


def download(url: str, dest_dir: Path, filename: str | None = None, retries: int = 2, timeout: float = 120.0,
             headers: dict[str, str] | None = None) -> Path:
    if not url.startswith(("https://", "http://")):
        raise invalid("Only http(s) URLs can be fetched.", {"url": url})
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / (filename or _safe_name(url))
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            with httpx.stream("GET", url, follow_redirects=True, timeout=timeout,
                              headers={"User-Agent": USER_AGENT, **(headers or {})}) as r:
                if r.status_code == 404:
                    raise unavailable_input("The input URL returned 404.", {"url": url})
                r.raise_for_status()
                total = 0
                tmp = dest.with_suffix(dest.suffix + ".part")
                with open(tmp, "wb") as f:
                    for chunk in r.iter_bytes(1 << 20):
                        total += len(chunk)
                        if total > MAX_DOWNLOAD_BYTES:
                            raise invalid("Input exceeds the worker download limit.", {"url": url})
                        f.write(chunk)
                tmp.replace(dest)
                return dest
        except WorkerError:
            raise
        except Exception as exc:  # network errors: retry with back-off
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise unavailable_input(f"Could not download input: {type(last).__name__}: {last}", {"url": url})


def s3_public_url(bucket: str, key: str, region: str = "us-west-2") -> str:
    return f"https://{bucket}.s3.{region}.amazonaws.com/{urllib.parse.quote(key)}"


def fetch_hf(repo: str, file: str, repo_type: str = "model", revision: str | None = None,
             cache_dir: Path | None = None) -> Path:
    try:
        from huggingface_hub import hf_hub_download
    except ImportError as exc:  # pragma: no cover
        raise WorkerError("internal", "huggingface_hub is not installed") from exc
    try:
        return Path(hf_hub_download(repo_id=repo, filename=file, repo_type=repo_type, revision=revision,
                                    cache_dir=str(cache_dir) if cache_dir else None))
    except Exception as exc:
        raise unavailable_input(f"Hugging Face download failed: {type(exc).__name__}: {exc}",
                                {"repo": repo, "file": file}) from exc


def fetch(source: dict[str, Any], dest_dir: Path) -> Path:
    """Fetch a single-file input reference (url, s3, hf) to a local path."""
    kind = source.get("type")
    if kind == "url":
        return download(source["url"], dest_dir, source.get("filename"))
    if kind == "s3":
        if "bucket" not in source or "key" not in source:
            raise invalid("An s3 input needs bucket and key.")
        url = s3_public_url(source["bucket"], source["key"], source.get("region", "us-west-2"))
        return download(url, dest_dir, Path(source["key"]).name)
    if kind == "hf":
        return fetch_hf(source["repo"], source["file"], source.get("repo_type", "model"), source.get("revision"))
    if kind == "inline":
        data = source.get("data")
        raw = json.dumps(data).encode()
        if len(raw) > 256 * 1024:
            raise invalid("Inline inputs must be under 256 kB; pass a reference instead.")
        dest_dir.mkdir(parents=True, exist_ok=True)
        p = dest_dir / "inline.json"
        p.write_bytes(raw)
        return p
    raise invalid(f"Input source type {kind!r} is not supported by this capability.")


def upload(put_url: str, path: Path, content_type: str | None, retries: int = 2) -> None:
    """PUT a file to a pre-signed URL issued by the backend (valid 30 min, one key)."""
    if not put_url.startswith("https://") and not put_url.startswith("http://127.0.0.1") \
            and not put_url.startswith("http://localhost"):
        raise invalid("Upload URLs must be https.")
    headers = {"User-Agent": USER_AGENT}
    if content_type:
        headers["Content-Type"] = content_type
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            with open(path, "rb") as f:
                r = httpx.put(put_url, content=f.read(), headers=headers, timeout=600)
            if r.status_code >= 400:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
            return
        except Exception as exc:
            last = exc
            time.sleep(2 * (attempt + 1))
    raise WorkerError("internal", f"Upload of {path.name} failed: {last}")


def key_from_url(put_url: str) -> str:
    return urllib.parse.unquote(urllib.parse.urlparse(put_url).path.lstrip("/"))
