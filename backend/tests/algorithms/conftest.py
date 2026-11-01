import time
from datetime import UTC, datetime, timedelta

import pytest


def monthly(start_year: int, values: list[float]) -> list[str]:
    out, y, m = [], start_year, 1
    for _ in values:
        out.append(datetime(y, m, 1, tzinfo=UTC).isoformat().replace("+00:00", "Z"))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def hourly(n: int, start: datetime | None = None) -> list[str]:
    s = start or datetime(2024, 1, 1, tzinfo=UTC)
    return [(s + timedelta(hours=i)).isoformat().replace("+00:00", "Z") for i in range(n)]


@pytest.fixture
def timed():
    def run(f, *a, limit_s: float = 2.0, **kw):
        t0 = time.perf_counter()
        out = f(*a, **kw)
        assert time.perf_counter() - t0 < limit_s, f"took longer than {limit_s} s"
        return out

    return run
