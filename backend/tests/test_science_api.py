"""Regions, plans, runs, Results, Jobs, Layers and tiles through the API, with the engine replaced
by a synthetic run (the live engine has its own test, marked network)."""

import asyncio
import os

import pytest

from icurus.engine.geo import buffer_km
from tests.helpers import signup

os.environ.setdefault("ICURUS_DATA_DIR", "/tmp/icurus-test-data")
JOSHIMATH = buffer_km({"type": "Point", "coordinates": [79.5644, 30.555]}, 5)
PLAN = {"theme": "vegetation", "periods": [{"label": "before", "window": "2022-10-01/2022-11-15"}, {"label": "after", "window": "2024-10-01/2024-11-15"}]}


async def wait_for(c, url, cond, tries=100):
    for _ in range(tries):
        r = (await c.get(url)).json()
        if cond(r):
            return r
        await asyncio.sleep(0.05)
    raise AssertionError(f"timed out: {r}")


async def project(c):
    await signup(c)
    return (await c.post("/projects", json={"name": "Joshimath slope study"})).json()["id"]


async def test_regions(client_factory):
    c = client_factory()
    pid = await project(c)
    r = await c.post(f"/projects/{pid}/regions", json={"name": "Joshimath, 5 km buffer", "geometry": JOSHIMATH})
    assert r.status_code == 201
    reg = r.json()
    assert reg["area_km2"] == pytest.approx(78.5, rel=0.01) and reg["source"] == "drawn" and not reg["over_limit"]
    bad = await c.post(f"/projects/{pid}/regions", json={"name": "Line", "geometry": {"type": "LineString", "coordinates": [[79, 30], [80, 31]]}})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_geometry"
    bow = {"type": "Polygon", "coordinates": [[[79, 30], [79.1, 30.1], [79.1, 30], [79, 30.1], [79, 30]]]}
    assert (await c.post(f"/projects/{pid}/regions", json={"name": "Bow tie", "geometry": bow})).status_code == 201  # repaired
    buf = await c.post(f"/projects/{pid}/regions/{reg['id']}/buffer", json={"km": 2})
    assert buf.json()["parent_id"] == reg["id"] and buf.json()["area_km2"] > reg["area_km2"]
    big = {"type": "Polygon", "coordinates": [[[78, 29], [80, 29], [80, 31], [78, 31], [78, 29]]]}
    assert (await c.post(f"/projects/{pid}/regions", json={"name": "Big", "geometry": big})).json()["over_limit"] is True
    batch = await c.post(f"/projects/{pid}/regions/batch", json={"regions": [{"name": "A", "geometry": JOSHIMATH, "source": "uploaded"}, {"name": "B", "geometry": bow, "source": "uploaded"}], "merge": True, "merged_name": "A and B"})
    assert [x["name"] for x in batch.json()] == ["A and B"]
    assert len((await c.get(f"/projects/{pid}/regions")).json()) == 5
    assert (await c.delete(f"/projects/{pid}/regions/{reg['id']}")).status_code == 204
    assert len((await c.get(f"/projects/{pid}/regions")).json()) == 4


async def test_plan_run_result_layers_tiles(client_factory, fake_engine):
    c = client_factory()
    pid = await project(c)
    reg = (await c.post(f"/projects/{pid}/regions", json={"name": "Joshimath, 5 km buffer", "geometry": JOSHIMATH})).json()
    r = await c.post(f"/projects/{pid}/plans", json={"plan": {**PLAN, "region": {"ref": f"region:{reg['id']}", "resolved_from": "around Joshimath"}}})
    assert r.status_code == 201, r.text
    plan = r.json()
    assert plan["status"] == "draft" and not plan["problems"] and len(plan["summary"]) == 6
    assert any(a["field"] == "max_cloud" for a in plan["assumptions"])
    # change an assumption on a draft: same Pipeline, recompiled (T3)
    p2 = (await c.patch(f"/projects/{pid}/plans/{plan['id']}", json={"plan": {"max_cloud": 30}})).json()
    assert p2["id"] == plan["id"] and "30 %" in p2["summary"][0]
    run = await c.post(f"/projects/{pid}/plans/{plan['id']}/run", json={})
    assert run.status_code == 202, run.text
    rid, jid = run.json()["result_id"], run.json()["job_id"]
    res = await wait_for(c, f"/projects/{pid}/results/{rid}", lambda x: x["status"] == "complete")
    assert res["grade"] == "B" and res["after_checks_km2"] == 2.7 and res["period"] == "2022 to 2024"
    assert res["pipeline"]["status"] == "executed" and res["versions"][0]["id"] == rid
    job = (await c.get(f"/projects/{pid}/jobs")).json()[0]
    assert job["id"] == jid and job["status"] == "done" and job["progress"] == 1.0 and job["log"]
    layers = (await c.get(f"/projects/{pid}/layers")).json()
    assert layers and layers[0]["kind"] == "result"
    tile_url = layers[0]["url"].replace("{z}", "12").replace("{x}", "2953").replace("{y}", "1682")
    t = await c.get(tile_url)
    assert t.status_code == 200 and t.headers["content-type"] == "image/png"
    assert (await c.get(tile_url.replace("sig=", "sig=x"))).status_code == 403
    # the Result picture is a signed link (works for <img> on web and desktop); a bad signature is refused
    assert res["preview_url"].startswith(f"/previews/{pid}/{rid}.png?sig=")
    assert (await c.get(res["preview_url"].replace("sig=", "sig=x"))).status_code == 403
    # editing an executed Pipeline creates version 2 (R-1); running it gives Result version 2
    v2 = (await c.patch(f"/projects/{pid}/plans/{plan['id']}", json={"plan": {"measure": {"threshold": 0.2}}})).json()
    assert v2["version"] == 2 and v2["parent_id"] == plan["id"]
    run2 = (await c.post(f"/projects/{pid}/plans/{v2['id']}/run", json={})).json()
    res2 = await wait_for(c, f"/projects/{pid}/results/{run2['result_id']}", lambda x: x["status"] == "complete")
    assert res2["version"] == 2 and res2["lineage"] == res["lineage"]
    listed = (await c.get(f"/projects/{pid}/results")).json()
    assert {x["id"]: x["newer_version"] for x in listed}[rid] == 2


async def test_viewers_cannot_run(client_factory, fake_engine):
    owner = client_factory()
    pid = await project(owner)
    reg = (await owner.post(f"/projects/{pid}/regions", json={"name": "J", "geometry": JOSHIMATH})).json()
    plan = (await owner.post(f"/projects/{pid}/plans", json={"plan": {**PLAN, "region": {"ref": f"region:{reg['id']}"}}})).json()
    viewer = client_factory()
    v = await signup(viewer, "Meera Iyer")
    tok = (await owner.post(f"/projects/{pid}/invitations", json={"email": v["email"], "role": "viewer"}))
    from tests.helpers import link_in_last_mail

    await viewer.post(f"/invitations/{link_in_last_mail(v['email']).rsplit('/', 1)[1]}/accept")
    assert (await viewer.get(f"/projects/{pid}/plans/{plan['id']}")).status_code == 200  # Viewers see the plan
    r = await viewer.post(f"/projects/{pid}/plans/{plan['id']}/run", json={})
    assert r.status_code == 403 and r.json()["error"]["message"] == "Viewers can read and comment."
    assert tok.status_code == 201


def test_empty_tile_is_a_valid_png():
    import io

    from PIL import Image

    from icurus.api.routes.tiles import EMPTY

    im = Image.open(io.BytesIO(EMPTY))
    im.load()
    assert im.size == (256, 256) and im.getextrema()[3] == (0, 0)


def test_diverging_tiles_render(tmp_path):
    """The index-difference layer renders with the diverging colour map (rio-tiler API)."""
    import io

    import numpy as np
    from PIL import Image

    from icurus.core.storage import store
    from icurus.core.tiles import render
    from icurus.engine import outputs
    from icurus.engine.geo import Grid, buffer_km

    g = Grid.for_region(buffer_km({"type": "Point", "coordinates": [79.5644, 30.555]}, 5), 60)
    arr = np.linspace(-0.5, 0.5, g.width * g.height, dtype="float32").reshape(g.height, g.width)
    key = outputs.write_cog(store(), "projects/ptest/results/x/difference.tif", g, arr, "float32", nodata=float("nan"), resampling="average")
    png = render(key, 12, 2953, 1682, {"type": "diverging", "range": [-0.5, 0.5]})
    assert png and Image.open(io.BytesIO(png)).mode in ("RGBA", "RGB")
