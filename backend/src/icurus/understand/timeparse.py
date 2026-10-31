"""Relative dates to intervals in the user's time zone (spec p. 30 Table 15). Every interpretation
becomes an assumption in plain words. The land season windows of the first release are one rule
here ("last monsoon")."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from icurus.understand.schema import TimeSpec

MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"], 1)}
MONTHS.update({k[:3]: v for k, v in list(MONTHS.items())})
SEASONS = {
    "spring": ((3, 1), (5, 15)),
    "summer": ((6, 1), (8, 31)),
    "monsoon": ((7, 1), (9, 15)),
    "post monsoon": ((10, 1), (11, 15)),
    "post-monsoon": ((10, 1), (11, 15)),
    "autumn": ((10, 1), (11, 15)),
    "winter": ((1, 1), (2, 28)),
    "dry season": ((2, 1), (4, 15)),
}


@dataclass
class Interval:
    start: datetime
    end: datetime
    text: str
    assumptions: list[str] = field(default_factory=list)

    def iso(self) -> tuple[str, str]:
        return self.start.isoformat().replace("+00:00", "Z"), self.end.isoformat().replace("+00:00", "Z")


def _d(s: str) -> datetime | None:
    s = s.strip()
    for fmt in ("%Y-%m-%dT%H:%MZ", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M%z", "%Y-%m-%d", "%Y-%m", "%Y"):
        try:
            d = datetime.strptime(s, fmt)
            return d if d.tzinfo else d.replace(tzinfo=UTC)
        except ValueError:
            continue
    try:
        d = datetime.fromisoformat(s)
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except ValueError:
        return None


def _day(d: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    a = datetime.combine(d, time.min, tz).astimezone(UTC)
    return a, a + timedelta(days=1)


def _month(y: int, m: int, tz: ZoneInfo) -> tuple[datetime, datetime]:
    a = datetime(y, m, 1, tzinfo=tz)
    b = datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=tz)
    return a.astimezone(UTC), b.astimezone(UTC)


def _year(y: int, tz: ZoneInfo) -> tuple[datetime, datetime]:
    return datetime(y, 1, 1, tzinfo=tz).astimezone(UTC), datetime(y + 1, 1, 1, tzinfo=tz).astimezone(UTC)


def _season(name: str, y: int, tz: ZoneInfo) -> tuple[datetime, datetime]:
    (m1, d1), (m2, d2) = SEASONS[name]
    return datetime(y, m1, d1, tzinfo=tz).astimezone(UTC), (datetime(y, m2, d2, tzinfo=tz) + timedelta(days=1)).astimezone(UTC)


def parse(spec: TimeSpec, now: datetime, tz_name: str = "UTC") -> Interval:
    """The interval a time specification means at `now` for a user in `tz_name`."""
    tz = ZoneInfo(tz_name)
    local = now.astimezone(tz)
    today = local.date()
    text = spec.text.strip()
    t = text.lower()
    zone = f" ({tz_name})" if tz_name != "UTC" else " (UTC)"

    # explicit dates from extraction win
    a, b = _d(spec.start) if spec.start else None, _d(spec.end) if spec.end else None
    if a and b:
        # one date for both ends means that whole day, not an empty interval
        return Interval(a, b if b > a else min(a + timedelta(days=1), max(now, a)), text)
    if a and not b:
        return Interval(a, now, text, [f"Until now, {today.isoformat()}{zone}"])

    if m := re.search(r"\b(?:last|past|previous)\s+(\d+)\s+(day|week|month|year)s?\b", t):
        n, unit = int(m.group(1)), m.group(2)
        days = {"day": 1, "week": 7, "month": 30, "year": 365}[unit] * n
        return Interval(now - timedelta(days=days), now, text, [f"The {n} {unit}{'s' if n > 1 else ''} up to now are taken as {days} days"])
    if re.search(r"\b(right now|now|currently|current|latest|today)\b", t) or spec.relative == "now":
        if "today" in t:
            s, e = _day(today, tz)
            return Interval(s, min(e, now), text, [f"Today is {today.isoformat()}{zone}"])
        return Interval(now - timedelta(days=1), now, text, ["Now means the last 24 hours, with the latest value first"])
    if "yesterday" in t:
        s, e = _day(today - timedelta(days=1), tz)
        return Interval(s, e, text, [f"Yesterday is {(today - timedelta(days=1)).isoformat()}{zone}"])
    if re.search(r"\bthis month\b", t):
        s, e = _month(today.year, today.month, tz)
        return Interval(s, min(e, now), text, [f"This month is {local:%B %Y}, up to today"])
    if re.search(r"\blast month\b", t):
        y, m = (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)
        s, e = _month(y, m, tz)
        return Interval(s, e, text, [f"Last month is {datetime(y, m, 1):%B %Y}"])
    if re.search(r"\bthis year\b", t):
        s, _ = _year(today.year, tz)
        return Interval(s, now, text, [f"This year is {today.year}, up to today"])
    if re.search(r"\blast year\b", t):
        s, e = _year(today.year - 1, tz)
        return Interval(s, e, text, [f"Last year is {today.year - 1}"])
    for name in sorted(SEASONS, key=len, reverse=True):
        if m := re.search(rf"\b(last|this|previous)\s+{re.escape(name)}\b", t):
            y = today.year
            s, e = _season(name, y, tz)
            if m.group(1) in ("last", "previous") and e > now:
                y -= 1
                s, e = _season(name, y, tz)
            (m1, d1), (m2, d2) = SEASONS[name]
            return Interval(s, min(e, now), text, [f"The {name} window is {d1} {_mname(m1)} to {d2} {_mname(m2)} {y}, the window the land engine uses"])
    if m := re.search(r"\b(?:between|from)\s+(\d{4})\s+(?:and|to)\s+(\d{4})\b", t) or re.search(r"\b(\d{4})\s+to\s+(\d{4})\b", t):
        y1, y2 = int(m.group(1)), int(m.group(2))
        s, _ = _year(y1, tz)
        _, e = _year(y2, tz)
        return Interval(s, min(e, now), text, [f"From the start of {y1} to the end of {y2}"])
    if m := re.search(r"\bsince\s+(\d{4})\b", t):
        y = int(m.group(1))
        s, _ = _year(y, tz)
        return Interval(s, now, text, [f"Since 1 January {y}, up to now"])
    if m := re.search(r"\b(early|mid|late)?\s*(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\s+(\d{4})\b", t):
        part, mo, y = m.group(1), MONTHS[m.group(2)], int(m.group(3))
        # an explicit day ("10 May 2024") is a single day
        if d := re.search(rf"\b(\d{{1,2}})\s+{m.group(2)}\s+{y}\b", t):
            s, e = _day(date(y, mo, int(d.group(1))), tz)
            return Interval(s, e, text, [f"The UTC day of {int(d.group(1))} {_mname(mo)} {y}" if tz_name == "UTC" else f"The day {int(d.group(1))} {_mname(mo)} {y}{zone}"])
        s, e = _month(y, mo, tz)
        if part:
            third = {"early": (1, 11), "mid": (11, 21), "late": (21, None)}[part]
            s2 = datetime(y, mo, third[0], tzinfo=tz).astimezone(UTC)
            e2 = datetime(y, mo, third[1], tzinfo=tz).astimezone(UTC) if third[1] else e
            return Interval(s2, e2, text, [f"{part.title()} {_mname(mo)} {y} is taken as days {third[0]} to {(third[1] or 32) - 1}"])
        return Interval(s, min(e, now), text, [f"The month of {_mname(mo)} {y}"])
    if m := re.search(r"\b(?:in\s+)?(\d{4})\b", t):
        y = int(m.group(1))
        s, e = _year(y, tz)
        return Interval(s, min(e, now), text, [f"The calendar year {y}"])
    # nothing stated: the recent past
    return Interval(now - timedelta(days=30), now, text, ["No time was given: the last 30 days"])


def _mname(m: int) -> str:
    return datetime(2000, m, 1).strftime("%B")
