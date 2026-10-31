"""Number and unit formatting (spec p. 49 Table 29). One function, `fmt`, makes every number a user
sees; the rest are its helpers for dates, durations and coordinates.

Reading of Table 29 (G-23): the "uncertainty to 2 significant figures, value to the same decimal
place" rule applies to a symmetric uncertainty (written with ±). An interval (low, high) keeps the
value at 3 significant figures and gives the bounds at the value's decimal place, as in the p. 48
finding ("about 12.8 km² (11.9 to 13.6 km²)").
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from icurus.findings.units import NO_UNIT, symbol

SUPERSCRIPT = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")
SYMMETRIC = {"sd", "se", "sigma", "pm", "standard_error", "standard_deviation"}


@dataclass
class Display:
    value: str
    range: str | None
    sentence: str


def _decimals_for_sig(x: float, sig: int) -> int:
    if x == 0:
        return sig - 1
    return max(0, sig - 1 - math.floor(math.log10(abs(x))))


def _group(n: int, locale: str) -> str:
    s = str(abs(n))
    if locale == "en-IN" and len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    else:
        s = f"{abs(n):,}"
    return ("-" if n < 0 else "") + s


def _num(x: float, decimals: int, locale: str) -> str:
    r = round(x, decimals)
    if decimals <= 0:
        return _group(round(r), locale)
    whole, frac = f"{abs(r):.{decimals}f}".split(".")
    return ("-" if r < 0 else "") + _group(int(whole), locale) + "." + frac


def sci(x: float, sig: int = 2) -> str:
    """3.2e-5 becomes 3.2 × 10⁻⁵."""
    if x == 0:
        return "0"
    e = math.floor(math.log10(abs(x)))
    m = x / 10**e
    if round(abs(m), sig - 1) >= 10:
        m, e = m / 10, e + 1
    return f"{m:.{sig - 1}f} × 10{str(e).translate(SUPERSCRIPT)}"


def _unit_text(unit: str, noun: str | None) -> str:
    if unit == "count":
        return f" {noun}" if noun else ""
    if unit in NO_UNIT:
        return ""
    s = symbol(unit)
    return s if s == "%" or s.startswith("°") else f" {s}"


def fmt(value: float | None, unit: str, uncertainty: dict | None = None, audience: str = "general", locale: str = "international", noun: str | None = None) -> Display:
    if value is None:
        return Display("not available", None, "not available")
    if isinstance(value, str):
        return Display(value, None, value)
    u = _unit_text(unit, noun)
    signed = unit.startswith("delta_")

    def sign(s: str, v: float) -> str:
        return ("+" + s) if signed and v > 0 else s

    if unit == "count":
        v = sign(_num(int(value), 0, locale), value) + u
        return Display(v, None, v)
    if unit == "percent":
        r = round(value, 1)
        about = abs(r - value) > 0.01 * max(abs(value), 1e-9)
        txt = f"{_num(r, 0 if r == int(r) else 1, locale)}%"
        return Display(txt, None, ("about " if about else "") + txt)
    mag = abs(value)
    use_sci = mag != 0 and (mag < 1e-3 or (mag >= 1e6 and audience == "researcher") or (audience == "researcher" and (mag < 1e-2 or mag >= 1e5)))
    if mag >= 1e6 and audience != "researcher" and unit in NO_UNIT:
        for word, base in (("billion", 1e9), ("million", 1e6)):
            if mag >= base:
                v = f"{value / base:.3g} {word}" + u
                return Display(v, None, v)
    unit_none = " (no unit)" if unit in ("1", "") and audience != "general" else ""
    if uncertainty and uncertainty.get("low") is not None and uncertainty.get("high") is not None and uncertainty["low"] != uncertainty["high"]:
        lo, hi = float(uncertainty["low"]), float(uncertainty["high"])
        half = (hi - lo) / 2
        symmetric = (uncertainty.get("type") in SYMMETRIC) or abs((value - lo) - (hi - value)) <= 1e-9 * max(1, mag)
        if use_sci:
            v = sci(value, 2) + u
            rng = f"{sci(lo, 2)} to {sci(hi, 2)}{u}"
            return Display(v, rng, f"about {v} ({rng})")
        if symmetric and uncertainty.get("type") in SYMMETRIC:
            d = _decimals_for_sig(half, 2)
            v = f"{sign(_num(value, d, locale), value)} ± {_num(half, d, locale)}{u}"
            return Display(v, None, v + unit_none)
        d = _decimals_for_sig(value, 3)
        v = sign(_num(value, d, locale), value) + u
        a, b = sign(_num(lo, d, locale), lo), sign(_num(hi, d, locale), hi)
        if a == b:  # an interval narrower than the shown precision
            return Display(v, None, v + unit_none)
        rng = f"{a} to {b}{u}"
        return Display(v, rng, f"about {v} ({rng})")
    if use_sci:
        v = sci(value, 2) + u
        return Display(v, None, v)
    d = _decimals_for_sig(value, 3)
    v = sign(_num(value, d, locale), value) + u
    return Display(v, None, v + unit_none)


def fmt_time(t: datetime | str, with_time: bool = True) -> str:
    """10 May 2024, 17:00 UTC."""
    d = datetime.fromisoformat(t) if isinstance(t, str) else t
    day = f"{d.day} {d:%B %Y}"
    return f"{day}, {d:%H:%M} UTC" if with_time else day


def fmt_duration(seconds: float) -> str:
    """2 days 6 hours; at most two units."""
    td = timedelta(seconds=round(seconds))
    parts = [(td.days, "day"), (td.seconds // 3600, "hour"), ((td.seconds % 3600) // 60, "minute"), (td.seconds % 60, "second")]
    words = [f"{n} {w}{'s' if n != 1 else ''}" for n, w in parts if n]
    return " ".join(words[:2]) if words else "0 seconds"


def fmt_latlon(lat: float, lon: float) -> str:
    return f"{abs(lat):.3f}° {'N' if lat >= 0 else 'S'}, {abs(lon):.3f}° {'E' if lon >= 0 else 'W'}"


def fmt_radec(ra_deg: float, dec_deg: float, audience: str = "general") -> str:
    if audience != "researcher":
        return f"RA {ra_deg:.3f}°, Dec {dec_deg:+.3f}°"
    h = ra_deg / 15
    hh, mm = int(h), int((h - int(h)) * 60)
    ss = ((h - hh) * 60 - mm) * 60
    a = abs(dec_deg)
    dd, dm = int(a), int((a - int(a)) * 60)
    ds = ((a - dd) * 60 - dm) * 60
    return f"RA {hh:02d}h {mm:02d}m {ss:04.1f}s, Dec {'-' if dec_deg < 0 else '+'}{dd:02d}° {dm:02d}′ {ds:02.0f}″"
