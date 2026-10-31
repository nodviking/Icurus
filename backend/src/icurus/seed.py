"""The Demo Project (DQ-9, R-15): real computations on stored demo inputs, never fixtures.

`icurus-seed-demo` runs the demo Pipelines once into a template Project. Each user's Demo Project is
a copy of that template (Regions, Pipelines, Results, Paper, a Comment), marked Demo throughout.
The copies share the template's stored outputs, which are immutable.
"""

from __future__ import annotations

import asyncio
import copy
import logging
import sys

from sqlalchemy import select

from icurus.core.ids import short_id
from icurus.db.models import (
    Comment,
    KeyValue,
    Layer,
    Membership,
    PaperBlock,
    Pipeline,
    Project,
    Region,
    Result,
    Role,
    User,
)
from icurus.db.session import maker
from icurus.engine.geo import buffer_km, geodesic_area_km2

log = logging.getLogger("icurus.seed")
KEY = "demo_template"

DEMOS = [
    {"name": "Joshimath, 5 km buffer", "point": [79.5644, 30.555], "km": 5, "theme": "vegetation", "periods": ["2022-10-01/2022-11-15", "2024-10-01/2024-11-15"], "title": "Vegetation change"},
    {"name": "Joshimath, 5 km buffer", "point": [79.5644, 30.555], "km": 5, "theme": "terrain", "periods": ["2022-10-01/2022-11-15", "2024-10-01/2024-11-15"], "title": "Slope scars"},
    {"name": "Morigaon, 6 km buffer", "point": [92.34, 26.25], "km": 6, "theme": "water", "periods": ["2022-04-20/2022-05-10", "2022-06-15/2022-06-30"], "title": "Flood extent", "sources": ["sentinel-1-rtc", "cop-dem-glo-30"]},
]


async def seed() -> str:
    from icurus.api.routes.science import create_plan
    from icurus.engine.templates import QueryPlan
    from icurus.worker import runner

    async with maker()() as db:
        kv = await db.get(KeyValue, KEY)
        if kv and await db.get(Project, kv.value.get("project_id")):
            return kv.value["project_id"]
        sysu = await db.scalar(select(User).where(User.email == "demo@icurus.app"))
        if not sysu:
            sysu = User(email="demo@icurus.app", name="ICURUS demo", email_verified=True)
            db.add(sysu)
            await db.flush()
        p = Project(name="Demo Project", description="A finished study of vegetation loss around Joshimath and a flood in Assam, with real computations on stored demo inputs.", theme="vegetation", demo=True, memberships=[])
        db.add(p)
        await db.flush()
        db.add(Membership(project_id=p.id, user_id=sysu.id, role=Role.owner))
        regions: dict[str, Region] = {}
        jobs = []
        for d in DEMOS:
            if d["name"] not in regions:
                g = buffer_km({"type": "Point", "coordinates": d["point"]}, d["km"])
                r = Region(project_id=p.id, name=d["name"], geometry=g, bbox=list(__import__("shapely").geometry.shape(g).bounds), area_km2=geodesic_area_km2(g), source="buffer", source_detail=f"Buffer of {d['km']} km", created_by=sysu.id)
                db.add(r)
                await db.flush()
                regions[d["name"]] = r
            plan = QueryPlan(theme=d["theme"], region={"ref": f"region:{regions[d['name']].id}"}, periods=[{"label": "before", "window": d["periods"][0]}, {"label": "after", "window": d["periods"][1]}], sources=d.get("sources") or ["sentinel-2-l2a", "cop-dem-glo-30"], title=d["title"])
            pl = await create_plan(db, p.id, sysu.id, plan)
            pl.status = "approved"
            res = Result(id=f"{short_id('r', 5)}.v1", lineage="", version=1, project_id=p.id, pipeline_id=pl.id, region_id=regions[d["name"]].id, title=d["title"], theme=d["theme"], status="queued", author_id=sysu.id, demo=True)
            res.lineage = res.id.split(".")[0]
            from icurus.db.models import Job

            job = Job(project_id=p.id, result_id=res.id, title=f"{d['title']}, v1", created_by=sysu.id)
            db.add_all([res, job])
            await db.commit()
            jobs.append((job.id, res.id))
        p_id = p.id
    for job_id, rid in jobs:
        log.info("running %s", rid)
        await runner.run_job(job_id)
    async with maker()() as db:
        done = (await db.scalars(select(Result).where(Result.project_id == p_id, Result.status == "complete"))).all()
        if not done:
            raise RuntimeError("No demo Result completed; the template was not saved.")
        # the Paper's figure is the signature Result: vegetation change, not whichever finished first
        first = next((r for r in done if r.theme == "vegetation"), done[0])
        db.add(PaperBlock(project_id=p_id, position=1, type="heading", content={"text": "Vegetation loss on the slopes around Joshimath", "level": 1}, updated_by=None))
        db.add(PaperBlock(project_id=p_id, position=2, type="paragraph", content={"text": "We measured vegetation loss around Joshimath between the post-monsoon seasons of 2022 and 2024, and screened it for cloud, terrain illumination and snow before reporting it."}))
        db.add(PaperBlock(project_id=p_id, position=3, type="figure", content={"caption": "Loss after checks, with the parts explained by checks in orange.", "number": 1}, result_id=first.id))
        from icurus.api.routes.paper import methods_paragraph

        db.add(PaperBlock(project_id=p_id, position=4, type="methods", content={"sentences": methods_paragraph(first, await db.get(Region, first.region_id)), "generated": True, "source": first.id}, result_id=first.id))
        sysu = await db.scalar(select(User).where(User.email == "demo@icurus.app"))
        db.add(Comment(project_id=p_id, anchor=f"result:{first.id}", author_id=sysu.id, text="Which slopes does CC-2 flag? Open Checks and click CC-2 to see its mask on the map."))
        kv = await db.get(KeyValue, KEY)
        if kv:
            kv.value = {"project_id": p_id}
        else:
            db.add(KeyValue(key=KEY, value={"project_id": p_id}))
        await db.commit()
    return p_id


async def copy_demo(db, project: Project, owner_id: str) -> None:
    """Copies the template into a user's own Demo Project (the user is Owner and can run it)."""
    kv = await db.get(KeyValue, KEY)
    if not kv:
        return
    tid = kv.value.get("project_id")
    regions = {r.id: r for r in (await db.scalars(select(Region).where(Region.project_id == tid))).all()}
    rmap = {}
    for r in regions.values():
        n = Region(project_id=project.id, name=r.name, geometry=r.geometry, bbox=r.bbox, area_km2=r.area_km2, source=r.source, source_detail=r.source_detail, created_by=owner_id)
        db.add(n)
        await db.flush()
        rmap[r.id] = n.id
    pmap, resmap = {}, {}
    for pl in (await db.scalars(select(Pipeline).where(Pipeline.project_id == tid))).all():
        lin = short_id("pl", 5)
        plan = copy.deepcopy(pl.plan)
        if plan.get("region", {}).get("ref"):
            plan["region"]["ref"] = f"region:{rmap.get(plan['region']['ref'].split(':')[1], '')}"
        n = Pipeline(id=f"{lin}.v1", lineage=lin, version=1, project_id=project.id, status=pl.status, spec=pl.spec, plan=plan, author_id=owner_id)
        db.add(n)
        pmap[pl.id] = n.id
    for r in (await db.scalars(select(Result).where(Result.project_id == tid, Result.status == "complete"))).all():
        lin = short_id("r", 5)
        n = Result(id=f"{lin}.v1", lineage=lin, version=1, project_id=project.id, pipeline_id=pmap.get(r.pipeline_id, r.pipeline_id), region_id=rmap.get(r.region_id), title=r.title, theme=r.theme, status="complete", grade=r.grade, values=r.values, checks=r.checks, reasons=r.reasons, evidence=r.evidence, outputs=r.outputs, execution=r.execution, author_id=owner_id, demo=True, finished_at=r.finished_at)
        db.add(n)
        resmap[r.id] = n.id
        for lay in (r.outputs or {}).get("layers", []) + list(((r.outputs or {}).get("slider") or {}).values()):
            db.add(Layer(project_id=project.id, name=f"{lay['title']} · {r.title}, v1", kind=lay["kind"], source=f"result:{n.id}", object_key=lay["key"], style=lay["style"], time=lay.get("date")))
    for b in (await db.scalars(select(PaperBlock).where(PaperBlock.project_id == tid))).all():
        c = copy.deepcopy(b.content)
        if c.get("source"):
            c["source"] = resmap.get(c["source"], c["source"])
        db.add(PaperBlock(project_id=project.id, position=b.position, type=b.type, content=c, result_id=resmap.get(b.result_id) if b.result_id else None, updated_by=owner_id))
    for c in (await db.scalars(select(Comment).where(Comment.project_id == tid))).all():
        anchor = c.anchor
        if anchor.startswith("result:"):
            anchor = f"result:{resmap.get(anchor.split(':', 1)[1], '')}"
        db.add(Comment(project_id=project.id, anchor=anchor, author_id=c.author_id, text=c.text))


def main() -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stdout)
    pid = asyncio.run(seed())
    print(f"Demo template Project: {pid}")
