"""Object storage keyed by path, local disk by default and S3-compatible (MinIO) when configured.
Result outputs and caches live here (ICU-VIS-001 §11.3)."""

from __future__ import annotations

import io
import os
import shutil
from pathlib import Path
from typing import Protocol

from icurus.core.config import ROOT, settings


class Store(Protocol):
    def put_bytes(self, key: str, data: bytes) -> None: ...
    def get_bytes(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...
    def local_path(self, key: str) -> str: ...
    def delete_prefix(self, prefix: str) -> None: ...


class LocalStore:
    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)

    def _p(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if not str(p).startswith(str(self.root.resolve())):
            raise ValueError("key escapes the store")
        return p

    def put_bytes(self, key: str, data: bytes) -> None:
        p = self._p(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".part")
        tmp.write_bytes(data)
        os.replace(tmp, p)

    def get_bytes(self, key: str) -> bytes:
        return self._p(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._p(key).exists()

    def local_path(self, key: str) -> str:
        return str(self._p(key))

    def delete_prefix(self, prefix: str) -> None:
        p = self._p(prefix)
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()


class S3Store:
    def __init__(self):
        import boto3

        s = settings()
        self.bucket = s.s3_bucket
        self.s3 = boto3.client("s3", endpoint_url=s.s3_endpoint, aws_access_key_id=s.s3_access_key, aws_secret_access_key=s.s3_secret_key)
        self.cache = LocalStore(ROOT / "backend" / ".data" / "s3-cache")

    def put_bytes(self, key: str, data: bytes) -> None:
        self.s3.upload_fileobj(io.BytesIO(data), self.bucket, key)
        self.cache.put_bytes(key, data)

    def get_bytes(self, key: str) -> bytes:
        if self.cache.exists(key):
            return self.cache.get_bytes(key)
        buf = io.BytesIO()
        self.s3.download_fileobj(self.bucket, key, buf)
        self.cache.put_bytes(key, buf.getvalue())
        return buf.getvalue()

    def exists(self, key: str) -> bool:
        if self.cache.exists(key):
            return True
        try:
            self.s3.head_object(Bucket=self.bucket, Key=key)
            return True
        except Exception:  # noqa: BLE001
            return False

    def local_path(self, key: str) -> str:
        """Tile reads want a file: S3 objects are cached locally on first use."""
        if not self.cache.exists(key):
            self.get_bytes(key)
        return self.cache.local_path(key)

    def delete_prefix(self, prefix: str) -> None:
        objs = self.s3.list_objects_v2(Bucket=self.bucket, Prefix=prefix).get("Contents", [])
        for o in objs:
            self.s3.delete_object(Bucket=self.bucket, Key=o["Key"])
        self.cache.delete_prefix(prefix)


_store: Store | None = None


def store() -> Store:
    global _store
    if _store is None:
        _store = S3Store() if settings().storage == "s3" else LocalStore(Path(settings().data_dir) / "objects")
    return _store
