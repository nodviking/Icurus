"""WP-05: the capability vocabulary, descriptors and the seeded registry (ICU-BE-003 §8.1, §8.2,
Appendix A and B)."""

from collections import Counter

import pytest
from sqlalchemy import func, select

from icurus.capabilities.descriptor import CapabilityDescriptor
from icurus.capabilities.registry import Registry, registry
from icurus.capabilities.seed import IMPLEMENTED_NOW, SPEC_STATUS
from icurus.capabilities.vocab import DATA_KINDS, MEASURANDS, SEED_DATA_KINDS
from icurus.db.models import Capability
from icurus.db.session import maker


def test_registry_loads_the_92_descriptors():
    r = registry()
    assert len(r) == 92  # the 84 rows of Appendix B and G-4 rows 85 to 92
    assert Counter(d.kind for d in r) == {"data": 39, "algorithm": 37, "model": 15, "composite": 1}
    # Appendix B target statuses, and the eight G-4 rows (planned in the spec's sense)
    assert Counter(SPEC_STATUS.values()) == {"implemented": 73, "experimental": 5, "planned": 14}


def test_ports_use_known_data_kinds_and_measurands():
    assert len(SEED_DATA_KINDS) == 34
    for d in registry():
        assert d.consumed_kinds() <= set(DATA_KINDS), d.id
        assert d.produced_kinds() <= set(DATA_KINDS), d.id
        assert set(d.measurands) <= set(MEASURANDS), d.id


def test_every_implemented_algorithm_has_code():
    from icurus.algorithms import ALGORITHMS, load_all

    load_all()
    for d in registry():
        if d.kind == "algorithm" and d.status == "implemented" and not d.id.startswith("algo.land."):
            assert d.id in ALGORITHMS, d.id


def test_status_is_honest():
    """G-10: only what this code base runs is implemented today."""
    now = {d.id for d in registry() if d.status == "implemented"}
    assert now == IMPLEMENTED_NOW
    assert all(registry().by_id(c) for c in IMPLEMENTED_NOW)


def test_lookups():
    r = registry()
    assert {d.id for d in r.producers("kp")} == {"data.swpc.kp", "algo.storm_rank"}
    assert {d.id for d in r.producers("area", "segment", "flood")} == {"model.prithvi.flood_segmentation"}
    assert "algo.gr_bvalue" in {d.id for d in r.consumers("event_catalogue")}
    assert "data.usgs.catalogue" in {d.id for d in r.makers("event_catalogue")}


def test_descriptor_rejects_unknown_vocabulary():
    base = {"id": "algo.x", "title": "X", "summary": "x", "kind": "algorithm", "operation": "measure", "produces": [{"kind": "scalar"}], "latency_s": {"p50": 1, "p95": 2}, "provenance_tag": "derived", "status": "planned", "licence": "x"}
    CapabilityDescriptor(**base)
    for bad in ({"operation": "guess"}, {"produces": [{"kind": "vibes"}]}, {"measurands": ["mood"]}, {"frames": ["mars"]}, {"checks": ["V-09"]}, {"id": "model.x"}):
        with pytest.raises(ValueError):
            CapabilityDescriptor(**{**base, **bad})
    with pytest.raises(ValueError, match="duplicate"):
        Registry([CapabilityDescriptor(**base), CapabilityDescriptor(**base)])


async def test_capabilities_api_grouped_by_operation(client):
    r = await client.get("/capabilities")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 92
    ops = [g["operation"] for g in body["groups"]]
    assert ops[0] == "retrieve" and len(ops) == len(set(ops))
    assert sum(len(g["capabilities"]) for g in body["groups"]) == 92
    for g in body["groups"]:
        assert all(c["operation"] == g["operation"] for c in g["capabilities"])
    one = (await client.get("/capabilities/model.prithvi.flood_segmentation")).json()
    assert one["host"]["worker"] == "terra" and one["validity"]["max_area_km2"] == 2500 and one["spec_status"] == "implemented" and one["status"] == "implemented"
    assert (await client.get("/capabilities/model.unknown")).status_code == 404


async def test_methods_lists_the_registry_and_keeps_land_steps(client):
    m = (await client.get("/public/methods")).json()
    assert len(m["capabilities"]) == 92 and m["tools"] and all(t["id"].startswith("T-") for t in m["tools"])


async def test_registry_syncs_to_the_database(client):
    async with maker()() as db:
        assert await registry().sync(db) == 92
        await registry().sync(db)  # idempotent
        assert await db.scalar(select(func.count()).select_from(Capability)) == 92
        row = await db.get(Capability, "data.swpc.kp")
        assert row.descriptor["measurands"] == ["kp"] and row.status == "implemented"  # WP-10a
