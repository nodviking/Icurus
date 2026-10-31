"""Reference series loaded into the store and refreshed daily (spec p. 47: climate series "are
small text files refreshed daily into the database; answers read the database, not the
network"). The index row lives in `data_cache`; the series in the object store (G-20)."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta

from icurus.data.http import client
from icurus.engine.errors import EngineError

log = logging.getLogger("icurus.data")
MAX_AGE = timedelta(days=1)


class ReferenceSeries:
    id: str
    url: str

    @property
    def key(self) -> str:
        return f"reference/series/{self.id}.json"

    def parse(self, text: str) -> dict:
        raise NotImplementedError

    def _store(self):
        from icurus.core.storage import store

        return store()

    async def refresh(self) -> dict:
        async with client(timeout=120) as http:
            r = await http.get(self.url)
        if r.status_code >= 400:
            raise EngineError("input_unavailable", f"{self.url} answered {r.status_code}.")
        series = self.parse(r.text)
        blob = {"refreshed_at": datetime.now(UTC).isoformat(), "url": self.url, "series": series}
        self._store().put_bytes(self.key, json.dumps(blob).encode())
        return series

    async def load(self) -> dict:
        """The stored series; refreshed when missing or older than a day, falling back to the
        stored copy when the source does not answer."""
        s = self._store()
        blob = json.loads(s.get_bytes(self.key)) if s.exists(self.key) else None
        if blob and datetime.fromisoformat(blob["refreshed_at"]) > datetime.now(UTC) - MAX_AGE:
            return blob["series"]
        try:
            return await self.refresh()
        except Exception:
            if blob:
                log.warning("%s not refreshed; using the copy from %s", self.id, blob["refreshed_at"])
                return blob["series"]
            raise


async def refresh_all() -> dict[str, str]:
    """The daily job: every reference series."""
    from icurus.data.climate import Gistemp, GmlCo2Global, GmlCo2Mlo, Oni
    from icurus.data.swpc import GfzKp

    out = {}
    for r in (GfzKp(), GmlCo2Mlo(), GmlCo2Global(), Gistemp(), Oni()):
        try:
            await r.refresh()
            out[r.id] = "ok"
        except Exception as e:  # noqa: BLE001 - one failing source does not stop the others
            out[r.id] = f"failed: {e}"
    return out
