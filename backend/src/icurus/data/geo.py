"""Where a resolved target is, for point and radius queries."""

from __future__ import annotations

from typing import Any

from icurus.engine.errors import EngineError


def point_of(target: dict[str, Any] | None) -> tuple[float, float]:
    """(lat, lon) of a target: its coordinates, or the centre of its GeoJSON bounding box."""
    if not target:
        raise EngineError("invalid_input", "This source needs a place.")
    c = target.get("coordinates") or {}
    for la, lo in (("latitude", "longitude"), ("lat", "lon")):
        if la in c and lo in c:
            return float(c[la]), float(c[lo])
    g = target.get("geometry")
    if g:
        xs, ys = [], []

        def walk(x):
            if isinstance(x[0], (int, float)):
                xs.append(x[0])
                ys.append(x[1])
            else:
                for y in x:
                    walk(y)

        walk(g["coordinates"])
        return (min(ys) + max(ys)) / 2, (min(xs) + max(xs)) / 2
    raise EngineError("invalid_input", f"{target.get('name', 'This target')} has no position.")
