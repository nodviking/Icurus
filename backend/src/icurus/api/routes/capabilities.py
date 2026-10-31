"""The capability registry, public read (ICU-BE-003 p. 57 Table 35): the Library Tools tab and the
Methods page list it."""

from fastapi import APIRouter

from icurus.capabilities.registry import registry
from icurus.capabilities.seed import SPEC_STATUS
from icurus.core.errors import not_found

router = APIRouter(tags=["capabilities"])


def _summary(d) -> dict:
    return {"id": d.id, "title": d.title, "summary": d.summary, "kind": d.kind, "operation": d.operation, "status": d.status, "host": d.host.model_dump(), "frames": d.frames, "measurands": d.measurands, "provenance_tag": d.provenance_tag, "licence": d.licence}


@router.get("/capabilities")
async def list_capabilities():
    """Every capability, grouped by operation."""
    r = registry()
    return {"count": len(r), "groups": [{"operation": op, "capabilities": [_summary(d) for d in caps]} for op, caps in r.grouped().items()]}


@router.get("/capabilities/{cid}")
async def get_capability(cid: str):
    d = registry().by_id(cid)
    if d is None:
        raise not_found("This capability")
    return {**d.model_dump(mode="json"), "spec_status": SPEC_STATUS.get(d.id)}
