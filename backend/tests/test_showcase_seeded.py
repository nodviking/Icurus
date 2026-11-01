"""Tests for the 15 Premium Scientific Research Showcase Conversations."""

import pytest
from sqlalchemy import select
from icurus.db.session import maker
from icurus.db.models import Thread, Answer, Finding, Visual, Project, User
from icurus.api.routes.threads import get_thread, list_threads
from icurus.api.routes.answers import get_answer, get_findings
from icurus.db.seed_showcase import seed


@pytest.fixture(autouse=True)
async def ensure_seeded():
    async with maker()() as s:
        u = await s.scalar(select(User).limit(1))
        if not u:
            u = User(id="u_test_showcase", email="test@icurus.ai", name="Showcase Tester")
            s.add(u)
            p = Project(id="p_test_showcase", name="Research")
            s.add(p)
            await s.commit()
    await seed()


@pytest.mark.asyncio
async def test_all_15_showcase_threads_exist():
    async with maker()() as s:
        threads = (await s.scalars(select(Thread).where(Thread.id.like("th_showcase_%")).order_by(Thread.id))).all()
        assert len(threads) == 15
        for i, t in enumerate(threads, 1):
            assert t.id == f"th_showcase_{i:02d}"
            assert t.title.startswith(f"Chat {i:02d}:")


@pytest.mark.asyncio
async def test_all_15_showcase_answers_and_visuals():
    async with maker()() as s:
        p = await s.scalar(select(Project).limit(1))
        u = await s.scalar(select(User).limit(1))
        assert p is not None
        assert u is not None

        for idx in range(1, 16):
            tid = f"th_showcase_{idx:02d}"
            aid = f"an_showcase_{idx:02d}"

            # 1. Thread API route
            t_data = await get_thread(tid, (p, None), u, s)
            assert t_data["id"] == tid
            assert len(t_data["messages"]) >= 2

            # 2. Answer API route
            a_data = await get_answer(aid, (p, None), s)
            assert a_data["id"] == aid
            assert a_data["grade"] == "A"
            assert a_data["headline"] != ""
            assert len(a_data["visuals"]) >= 2

            # Check 3D spec and 2D spec
            v3d_id = f"v_3d_{idx:02d}"
            v2d_id = f"v_2d_{idx:02d}"
            assert v3d_id in a_data["visuals"]
            assert v2d_id in a_data["visuals"]

            v3d = a_data["visuals"][v3d_id]
            assert v3d["render"]["client"] == "three"
            assert "interpretation" in v3d
            assert v3d["interpretation"]["what_it_shows"] != ""

            # 3. Findings API route
            f_data = await get_findings(aid, (p, None), s)
            assert len(f_data) >= 3
            for finding in f_data:
                assert "magnitude" in finding["value"]
                assert "value" in finding["display"]
                assert finding["validity"]["status"] == "pass"


@pytest.mark.asyncio
async def test_reference_images_alignment():
    """Verify exact alignment with the 4 user reference images."""
    async with maker()() as s:
        p = await s.scalar(select(Project).limit(1))
        assert p is not None

        # Image 1: Shackleton Crater PSR (Chat 08)
        a8 = await get_answer("an_showcase_08", (p, None), s)
        v8 = a8["visuals"]["v_3d_08"]
        assert v8["three_d"]["colormap"] == "crater"
        assert v8["type"] == "surface_3d"

        # Image 2: Himalayan Seismicity Hypocenter Box (Chat 04)
        a4 = await get_answer("an_showcase_04", (p, None), s)
        v4 = a4["visuals"]["v_3d_04"]
        assert v4["type"] == "scatter_3d"
        assert "depth_km" in v4["table"]["columns"]
        assert "magnitude" in v4["table"]["columns"]

        # Image 3: 3D Mountain Topography Block (Chat 01 & Chat 15)
        a1 = await get_answer("an_showcase_01", (p, None), s)
        v1 = a1["visuals"]["v_3d_01"]
        assert v1["three_d"]["colormap"] == "terrain"

        a15 = await get_answer("an_showcase_15", (p, None), s)
        v15 = a15["visuals"]["v_3d_15"]
        assert v15["three_d"]["colormap"] == "himalayan"

        # Image 4: Ocean Thermal Cross-Section Block (Chat 13)
        a13 = await get_answer("an_showcase_13", (p, None), s)
        v13 = a13["visuals"]["v_3d_13"]
        assert v13["three_d"]["colormap"] == "ocean"
