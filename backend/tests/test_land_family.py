"""WP-12: the land engine as a capability family (ICU-BE-003 p. 13 Table 4, p. 43 §13.2). A land
question through the new pipeline runs the same plan through the same engine as the old pipeline
and gives the same numbers."""

from icurus.conversation.service import AskRequest, answer
from tests.test_modes import NOW, deps, gateway, thread_for

LAND = {
    "question": "How much vegetation was lost around Joshimath between 2022 and 2024?",
    "language": "en",
    "kind": "analytical",
    "targets": [{"text": "Joshimath", "frame": "earth_geographic", "role": "subject"}],
    "time": {"text": "between 2022 and 2024", "start": "2022-01-01", "end": "2024-12-31", "relative": "historical"},
    "asks": [{"operation": "compare", "measurand": "area", "object": "vegetation_change", "sub_question": None}],
    "comparison": {"type": "before_after", "against": "2022"},
    "audience": "general",
    "output_hints": ["map"],
    "assumptions": [],
    "clarify": None,
}


async def test_land_question_through_the_new_pipeline(client, world, fake_engine):
    from icurus.db.models import Result
    from icurus.db.session import maker

    uid, pid, tid = await thread_for(client)
    d, posted = deps(gateway([LAND]))
    res = await answer(AskRequest(pid, tid, uid, LAND["question"], "base"), d)
    assert res.status == "complete", (res.status, posted[-1])
    assert res.selection.choice[0].root.cap.id == "algo.land.change_quantification", res.selection.reasons
    changed = next(f for f in res.findings if f.title.lower().startswith("changed area") and "before" not in f.title.lower())
    assert changed.value.magnitude == 2.7 and changed.value.unit == "km^2"
    got = {c.id: c.result for c in changed.validity.checks}
    assert got["V-08"] == "pass" and got["V-02"] == "pass" and got["V-03"] == "pass" and got["V-01"] == "pass"  # CC-1 to CC-8 and coverage
    assert res.document["trust"]["grade"] in ("A", "B")
    # the old pipeline on the same Result row: same numbers, and no Thread message from the land orchestrator
    assert len(fake_engine) == 1
    async with maker()() as db:
        r = await db.get(Result, fake_engine[0])
        assert r.values["after_checks_km2"] == changed.value.magnitude and r.thread_id is None and r.status == "complete"


async def test_same_plan_as_the_old_pipeline():
    from datetime import datetime

    from icurus.engine.capability import periods_for
    from icurus.orchestrator.service import default_season, window

    p, notes = periods_for(datetime(2022, 1, 1), datetime(2025, 1, 1), 79.56, 30.55)
    season, _ = default_season(79.56, 30.55)
    assert [x.window for x in p] == [window(2022, season), window(2024, season)] and notes
    p, notes = periods_for(datetime(2024, 6, 1), datetime(2024, 9, 1), 79.56, 30.55)
    assert [x.window for x in p] == ["2023-06-01/2023-08-31", "2024-06-01/2024-08-31"]
    _ = NOW
