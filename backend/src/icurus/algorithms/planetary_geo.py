"""Shared lunar geometry: great-circle distance on a sphere of radius 1737.4 km (spec p. 44)."""

from __future__ import annotations

import math

MOON_RADIUS_KM = 1737.4


def moon_distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2, dl = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * MOON_RADIUS_KM * math.asin(min(1.0, math.sqrt(h)))
