"""Map tiles for Result layers, rendered from COGs in object storage with rio-tiler (TiTiler's
engine). Tile URLs are signed: Result outputs are immutable, and a signed URL lets a Snapshot show
its layers without a session (R-18) while nothing else is reachable."""

from __future__ import annotations

import hashlib
import hmac
from functools import lru_cache

import numpy as np

from icurus.core.config import settings
from icurus.core.storage import store
from icurus.engine.outputs import CLASS_MAPS


def sign(key: str) -> str:
    return hmac.new(settings().secret_key.encode(), key.encode(), hashlib.sha256).hexdigest()[:24]


def verify(key: str, sig: str) -> bool:
    return hmac.compare_digest(sign(key), sig or "")


@lru_cache(maxsize=1)
def _rdbu() -> dict:
    from rio_tiler.colormap import cmap

    return cmap.get("rdbu")


def render(key: str, z: int, x: int, y: int, style: dict) -> bytes | None:
    from rio_tiler.errors import TileOutsideBounds
    from rio_tiler.io import Reader

    path = store().local_path(key)
    try:
        with Reader(path) as src:
            img = src.tile(x, y, z, tilesize=256, resampling_method="nearest" if style.get("type") == "classes" else "bilinear")
    except TileOutsideBounds:
        return None
    kind = style.get("type")
    if kind == "classes":
        cm = {k: v for k, v in CLASS_MAPS.get(style.get("map", "change"), {}).items()}
        return img.render(img_format="PNG", colormap=cm)
    if kind == "diverging":
        lo, hi = style.get("range", [-1, 1])
        from rio_tiler.models import ImageData

        data = img.data[0].astype("float32")
        valid = np.isfinite(data) & (img.mask > 0)
        scaled = np.where(valid, np.clip((data - lo) / (hi - lo + 1e-12) * 254 + 1, 1, 255), 0).astype("uint8")
        cm = dict(_rdbu())
        cm[0] = (0, 0, 0, 0)
        out = ImageData(np.ma.MaskedArray(scaled[None], mask=~valid[None]))
        return out.render(img_format="PNG", colormap=cm)
    return img.render(img_format="PNG")
