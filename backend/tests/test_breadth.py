"""M5: Paper, Comments, Data, formula Tools, Catalogue, Project settings, public Methods and Status."""

import asyncio
import io

import numpy as np

from tests.helpers import link_in_last_mail, signup
from tests.test_share import project_with_result


async def test_paper_blocks_figures_locks_and_export(client_factory, fake_engine):
    a = client_factory()
    pid, rid = await project_with_result(a)
    h = (await a.post(f"/projects/{pid}/paper/blocks", json={"type": "heading", "content": {"text": "Results", "level": 2}})).json()
    f = (await a.post(f"/projects/{pid}/paper/blocks", json={"type": "figure", "result_id": rid})).json()
    assert f["figure"]["version"] == 1 and f["figure"]["grade"] == "B" and f["content"]["number"] == 1
    m = (await a.post(f"/projects/{pid}/paper/blocks", json={"type": "methods", "result_id": rid, "after": f["id"]})).json()
    assert m["content"]["generated"] and len(m["content"]["sentences"]) == 4
    assert (await a.patch(f"/projects/{pid}/paper/blocks/{m['id']}", json={"content": {"text": "x"}})).json()["error"]["code"] == "generated"
    paper = (await a.get(f"/projects/{pid}/paper")).json()
    assert [b["type"] for b in paper["blocks"]] == ["heading", "figure", "methods"]
    # block-level locking (WS-11.e)
    b = client_factory()
    u = await signup(b, "Dr Rao")
    await a.post(f"/projects/{pid}/invitations", json={"email": u["email"], "role": "editor"})
    await b.post(f"/invitations/{link_in_last_mail(u['email']).rsplit('/', 1)[1]}/accept")
    assert (await a.post(f"/projects/{pid}/paper/blocks/{h['id']}/lock")).status_code == 200
    assert (await b.patch(f"/projects/{pid}/paper/blocks/{h['id']}", json={"content": {"text": "Mine"}})).status_code == 423
    await a.delete(f"/projects/{pid}/paper/blocks/{h['id']}/lock")
    assert (await b.patch(f"/projects/{pid}/paper/blocks/{h['id']}", json={"content": {"text": "Findings"}})).status_code == 200
    z = await a.get(f"/projects/{pid}/paper/export?format=markdown")
    import zipfile

    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    md = zipfile.ZipFile(io.BytesIO(z.content)).read("paper.md").decode()
    assert "paper.md" in names and "## Data credits" in md and "Grade B (provisional)" in md
    snap = (await a.post(f"/projects/{pid}/snapshots", json={"kind": "paper"})).json()
    v = (await client_factory().get(f"/public/snapshots/{snap['token']}")).json()
    assert v["kind"] == "paper" and v["frozen"]["blocks"][1]["result"]["grade"] == "B"


async def test_comments(client_factory, fake_engine):
    a = client_factory()
    pid, rid = await project_with_result(a)
    c = (await a.post(f"/projects/{pid}/comments", json={"text": "Which slopes?", "anchor": f"result:{rid}"})).json()
    r = (await a.post(f"/projects/{pid}/comments", json={"text": "The western ones.", "parent_id": c["id"]})).json()
    assert r["anchor"] == f"result:{rid}"
    pin = await a.post(f"/projects/{pid}/comments", json={"text": "Road cut?", "anchor": "point", "lon": 79.57, "lat": 30.55, "cam": {"zoom": 13}})
    assert pin.status_code == 201
    assert len((await a.get(f"/projects/{pid}/comments?anchor=result:{rid}")).json()) == 2
    await a.patch(f"/projects/{pid}/comments/{c['id']}", json={"resolved": True})
    open_ = (await a.get(f"/projects/{pid}/comments?status=open")).json()
    assert [x["text"] for x in open_] == ["Road cut?"]


def tiny_geotiff(crs=True) -> bytes:
    import rasterio
    from rasterio.transform import from_origin

    buf = io.BytesIO()
    prof = {"driver": "GTiff", "width": 64, "height": 64, "count": 4, "dtype": "float32", "transform": from_origin(500000, 3380000, 10, 10)}
    if crs:
        prof["crs"] = "EPSG:32644"
    with rasterio.MemoryFile() as mem:
        with mem.open(**prof) as dst:
            dst.write(np.random.default_rng(0).random((4, 64, 64), dtype="float32"))
            dst.set_band_description(4, "nir")
            dst.set_band_description(3, "red")
        buf.write(mem.read())
    return buf.getvalue()


async def test_dataset_upload_details_and_versions(client_factory):
    a = client_factory()
    await signup(a)
    pid = (await a.post("/projects", json={"name": "P"})).json()["id"]
    r = await a.post(f"/projects/{pid}/datasets/upload?name=field_plots.tif", content=tiny_geotiff())
    assert r.status_code == 201
    did = r.json()["id"]
    for _ in range(100):
        d = (await a.get(f"/projects/{pid}/datasets")).json()[0]
        if d["current"]["status"] not in ("uploading", "reading"):
            break
        await asyncio.sleep(0.05)
    v = d["current"]
    assert v["status"] == "needs_details" and v["missing"] == ["acquisition date", "licence"]
    assert v["meta"]["crs"] == "EPSG:32644" and v["meta"]["count"] == 4 and v["meta"]["resolution_m"] == 10
    assert {b["index"]: b["standard"] for b in v["bands"]}[4] == "nir"
    v = (await a.patch(f"/projects/{pid}/datasets/{did}/versions/{v['id']}", json={"acquired": "2024-10-12", "licence": "Own data", "bands": [{"index": 1, "standard": "blue"}, {"index": 2, "standard": "green"}]})).json()
    assert v["status"] == "ready" and set(v["enables"]) >= {"NDVI", "NDWI", "EVI"}
    r2 = await a.post(f"/projects/{pid}/datasets/upload?name=field_plots.tif", content=tiny_geotiff())
    assert [x["version"] for x in r2.json()["versions"]] == [2, 1]
    bad = await a.post(f"/projects/{pid}/datasets/upload?name=scan_042.tif", content=tiny_geotiff(crs=False))
    for _ in range(100):
        ds = {d["name"]: d for d in (await a.get(f"/projects/{pid}/datasets")).json()}
        if ds["scan_042.tif"]["current"]["status"] == "rejected":
            break
        await asyncio.sleep(0.05)
    assert "no coordinate system" in ds["scan_042.tif"]["current"]["error"]
    assert bad.status_code == 201


async def test_formula_tools_and_r12(client_factory):
    a = client_factory()
    await signup(a, "Dr Rao")
    pid = (await a.post("/projects", json={"name": "P"})).json()["id"]
    v = (await a.post(f"/projects/{pid}/tools/validate", json={"expression": "(nri - red) / (nir + red + L) * (1 + L)", "constants": {"L": 0.5}})).json()
    assert not v["ok"] and v["error"]["suggestion"] == "nir"
    t = (await a.post(f"/projects/{pid}/tools", json={"name": "SAVI (L = 0.5)", "expression": "(nir - red) / (nir + red + L) * (1 + L)", "constants": {"L": 0.5}})).json()
    assert t["status"] == "Only you" and t["scope"] == "private"
    got = (await a.get(f"/projects/{pid}/tools/{t['id']}")).json()
    assert got["validation"]["ok"] and got["validation"]["uses"] == ["L", "nir", "red"]
    s = await a.post(f"/projects/{pid}/tools/{t['id']}/share", json={})
    assert s.status_code == 409 and s.json()["error"]["code"] == "benchmark_required"
    r = await a.post(f"/projects/{pid}/tools/{t['id']}/benchmark")
    assert r.json()["error"]["code"] == "no_cases"
    tools = (await a.get(f"/projects/{pid}/tools")).json()
    assert any(b["id"] == "T-11" for b in tools["builtin"])


async def test_project_settings_and_public_pages(client_factory, fake_engine):
    a = client_factory()
    pid, _ = await project_with_result(a)
    s = (await a.patch(f"/projects/{pid}/settings", json={"defaults": {"max_cloud": 30, "season": "summer"}})).json()
    assert s["defaults"] == {"max_cloud": 30, "season": "summer"} and s["can_edit"]
    log = (await a.get(f"/projects/{pid}/audit")).json()
    assert log[0]["action"] == "project.settings_changed" and any(e["action"] == "run.started" for e in log)
    m = (await client_factory().get("/public/methods")).json()
    cc2 = next(c for c in m["checks"] if c["id"] == "CC-2")
    assert "0.15" in cc2["how"] and "10" in cc2["how"] and len(m["grades"]) == 4
    assert any(d["id"] == "sentinel-2-l2a" for d in m["data"])
    col = (await a.get(f"/projects/{pid}/catalogue")).json()
    assert {c["id"] for c in col["public"]} >= {"sentinel-2-l2a", "cop-dem-glo-30"}
