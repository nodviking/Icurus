"""Calibrated wording (spec p. 49 Table 30)."""

from __future__ import annotations


def probability(p: float) -> str:
    """p in 0 to 1, the likelihood scale used in climate assessment."""
    if p >= 0.99:
        return "virtually certain"
    if p >= 0.90:
        return "very likely"
    if p >= 0.66:
        return "likely"
    if p >= 0.33:
        return "about as likely as not"
    if p >= 0.10:
        return "unlikely"
    return "very unlikely"


def trend_p(p: float) -> str:
    if p < 0.01:
        return "very unlikely to be chance"
    if p <= 0.05:
        return "unlikely to be chance"
    return "no clear trend"


def anomaly_z(z: float) -> str:
    a = abs(z)
    if a < 1:
        return "normal"
    if a < 2:
        return "unusual"
    if a < 3:
        return "very unusual"
    return "exceptional"


NOAA = {"1": "minor", "2": "moderate", "3": "strong", "4": "severe", "5": "extreme"}


def noaa_scale(code: str) -> str:
    return NOAA.get(code[-1:], "below the scale")


def validity(status: str) -> str | None:
    return {"pass": None, "warn": "with a caveat", "fail": "withheld: a check failed"}.get(status)
