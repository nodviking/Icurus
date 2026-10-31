"""The capability registry (spec p. 29 §8.2): code is the source of truth; on API start-up it is
copied into the `capabilities` table for the UI."""

from __future__ import annotations

from collections import defaultdict
from functools import lru_cache

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from icurus.capabilities.descriptor import CapabilityDescriptor
from icurus.capabilities.vocab import OPERATIONS


class Registry:
    def __init__(self, descriptors: list[CapabilityDescriptor]) -> None:
        self._by_id: dict[str, CapabilityDescriptor] = {}
        for d in descriptors:
            if d.id in self._by_id:
                raise ValueError(f"duplicate capability {d.id}")
            self._by_id[d.id] = d

    def __len__(self) -> int:
        return len(self._by_id)

    def __iter__(self):
        return iter(self._by_id.values())

    def by_id(self, cid: str) -> CapabilityDescriptor | None:
        return self._by_id.get(cid)

    def producers(self, measurand: str | None = None, operation: str | None = None, obj: str | None = None) -> list[CapabilityDescriptor]:
        """Capabilities that produce a measurand by an operation, optionally about an object."""
        out = []
        for d in self:
            if operation and d.operation != operation:
                continue
            if measurand and measurand not in d.measurands:
                continue
            if obj and d.objects and obj not in d.objects:
                continue
            out.append(d)
        return out

    def consumers(self, kind: str) -> list[CapabilityDescriptor]:
        return [d for d in self if kind in d.consumed_kinds()]

    def makers(self, kind: str) -> list[CapabilityDescriptor]:
        """Capabilities whose output includes a data kind."""
        return [d for d in self if kind in d.produced_kinds()]

    def grouped(self) -> dict[str, list[CapabilityDescriptor]]:
        g: dict[str, list[CapabilityDescriptor]] = defaultdict(list)
        for d in self:
            g[d.operation].append(d)
        return {op: g[op] for op in OPERATIONS if op in g}

    async def sync(self, db: AsyncSession) -> int:
        """Upserts every descriptor into the `capabilities` table."""
        from icurus.db.models import Capability

        t = Capability.__table__
        for d in self:
            stmt = insert(t).values(id=d.id, version=d.version, descriptor=d.model_dump(mode="json"), status=d.status)
            await db.execute(stmt.on_conflict_do_update(index_elements=[t.c.id], set_={"version": d.version, "descriptor": stmt.excluded.descriptor, "status": d.status, "updated_at": stmt.excluded.updated_at}))
        await db.commit()
        return len(self)


@lru_cache
def registry() -> Registry:
    from icurus.capabilities.seed import build

    return Registry(build())
