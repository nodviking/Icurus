import asyncio

from fastapi import APIRouter, Response
from sqlalchemy import select

from icurus.api.deps import Db
from icurus.core.errors import ApiError
from icurus.core.tiles import render, verify
from icurus.db.models import Layer

router = APIRouter(tags=["tiles"])
def _empty_png() -> bytes:
    """A valid fully transparent 256 by 256 PNG for tiles outside a layer's extent."""
    import struct
    import zlib

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + b"\x00\x00\x00\x00" * 256 for _ in range(256))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 256, 256, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


EMPTY = _empty_png()


@router.get("/tiles/{project_id}/{z}/{x}/{y}.png")
async def tile(project_id: str, z: int, x: int, y: int, key: str, sig: str, db: Db, style: str | None = None):
    if not key.startswith("projects/") or ".." in key or not verify(key, sig):
        raise ApiError(403, "no_access", "This tile link is not valid.")
    lay = await db.scalar(select(Layer).where(Layer.project_id == project_id, Layer.object_key == key))
    st = lay.style if lay else _style_from_key(key)
    png = await asyncio.to_thread(render, key, z, x, y, st)
    return Response(png or EMPTY, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


def _style_from_key(key: str) -> dict:
    name = key.rsplit("/", 1)[-1]
    if name.startswith("rgb-"):
        return {"type": "rgb"}
    if name.startswith("difference"):
        return {"type": "diverging", "range": [-0.5, 0.5]}
    if name.startswith("mask-cc-5"):
        return {"type": "classes", "map": "excluded"}
    if name.startswith("mask-"):
        return {"type": "classes", "map": "mask"}
    return {"type": "classes", "map": "change"}
