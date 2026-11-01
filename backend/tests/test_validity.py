"""WP-17: validity checks V-01 to V-08 and the generalised grade (ICU-BE-003 §19)."""

from icurus.capabilities.registry import registry
from icurus.conversation.service import AskRequest, answer
from icurus.findings.model import Check, Display, Finding, Provenance, Validity, Value
from icurus.findings.pipeline import TaskOutput, process
from icurus.findings.validity import NOT_OFFICIAL, cross_source, grade, honesty_notes, validate
from tests.test_modes import EX, deps, gateway, thread_for


def F(title="Peak value of kp", v=9.0, unit="1", status="pass", checks=(), ask=0, tag="measured", cap="data.swpc.kp", importance=1.0):
    return Finding(ask_index=ask, kind="quantity", title=title, value=Value(magnitude=v, unit=unit), display=Display(value=str(v), sentence=str(v)), provenance=Provenance(tag=tag, capability=cap), validity=Validity(status=status, checks=list(checks)), importance=importance)


def run(cid, raw, ask=0):
    return process(TaskOutput(registry().by_id(cid), raw, "t1", ask), validator=validate)


def checks_of(fs, title):
    f = next(x for x in fs if x.title == title)
    return {c.id: c.result for c in f.validity.checks}, f


def test_plausibility_and_coverage():
    raw = {"source": "data.swpc.kp", "kind": "index_series", "data": {"times": ["2024-05-10T00:00:00Z", "2024-05-10T03:00:00Z", "2024-05-10T06:00:00Z"], "values": [5.0, 12.0, None], "unit": "1", "measurand": "kp"}}
    c, f = checks_of(run("data.swpc.kp", raw), "Peak value of kp")
    assert c["V-04"] == "fail" and f.validity.status == "fail"  # Kp 12 is impossible
    assert c["V-01"] == "warn"  # a third of the series is missing


def test_trend_needs_ten_points_and_seismic_confounders():
    raw = {"kind": "trend_estimate", "quantities": {"slope": {"value": 0.3, "unit": "degC/decade"}, "n": {"value": 6, "unit": "count"}}}
    c, _ = checks_of(run("algo.sen_slope", raw), "Trend")
    assert c["V-06"] == "fail"
    rate = {"kind": "trend_estimate", "quantities": {"rate_slope": {"value": 1.0, "unit": "count/month per year"}, "months": {"value": 72, "unit": "count"}}, "aftershock_sequences": [{"mainshock": "big"}]}
    c, _ = checks_of(run("algo.event_rate_trend", rate), "Change in the monthly earthquake rate")
    assert c["V-08"] == "warn" and c["V-06"] == "pass"


def test_model_checks():
    raw = {"quantities": {"water_area": {"value": 12.8, "unit": "km^2"}, "water_area_at_p0.4": {"value": 13.6, "unit": "km^2"}, "water_area_at_p0.6": {"value": 11.9, "unit": "km^2"}, "valid_fraction": {"value": 0.93, "unit": "1"}}, "input_stats": {"cloud_fraction": 0.04}, "warnings": []}
    c, f = checks_of(run("model.prithvi.flood_segmentation", raw), "Water area")
    assert {k: c[k] for k in ("V-01", "V-02", "V-03", "V-04")} == {"V-01": "pass", "V-02": "pass", "V-03": "pass", "V-04": "pass"}
    assert f.validity.status == "pass"
    cloudy = {**raw, "input_stats": {"cloud_fraction": 0.6}, "warnings": ["inputs outside the training range"]}
    c, _ = checks_of(run("model.prithvi.flood_segmentation", cloudy), "Water area")
    assert c["V-02"] == "fail" and c["V-03"] == "warn"


def test_grade_rules():
    ok = Check(id="V-04", result="pass", note="ok")
    warn = Check(id="V-01", result="warn", note="80% coverage")
    bad = Check(id="V-04", result="fail", note="12 is outside 0 to 9")
    assert grade([F(checks=[ok])])[0] == "A"
    assert grade([F(checks=[ok, warn], status="warn")])[0] == "B"
    assert grade([F(checks=[warn, warn, warn], status="warn")])[0] == "C"
    letter, reasons = grade([F(checks=[bad], status="fail")])
    assert letter == "D" and "V-04" in reasons[0] and "12 is outside" in reasons[0]  # a failing key finding gives D with that reason
    assert grade([F(checks=[ok], tag="model_prediction")])[0] == "C"  # no independent check
    assert grade([F(checks=[Check(id="V-02", result="could_not_run", note="")])])[0] == "C"
    assert grade([F(checks=[ok])], explanation=True) == (None, [])  # explanations carry no grade
    # only key findings count: a failing auxiliary finding of the same ask does not
    assert grade([F(checks=[ok], importance=1.0), F(title="Sample size", checks=[bad], status="fail", importance=0.1)])[0] == "A"


def test_cross_source_agreement_and_honesty():
    a = F(v=10.0, cap="data.gistemp.global", checks=[Check(id="V-04", result="pass", note="")])
    b = F(v=13.0, cap="data.era5.cds")
    out = cross_source([a, b])
    assert out[0].validity.status == "warn" and out[0].validity.checks[-1].id == "V-05"
    notes = honesty_notes(out)
    assert any("disagree" in n for n in notes)
    assert NOT_OFFICIAL in honesty_notes([F(tag="forecast")])


async def test_methods_page_lists_v01_to_v08(client):
    m = (await client.get("/public/methods")).json()
    assert [c["id"] for c in m["validity_checks"]] == [f"V-0{i}" for i in range(1, 9)]
    assert [g["grade"] for g in m["answer_grades"]] == ["A", "B", "C", "D"]


async def test_answers_carry_a_grade_with_reasons(client, world):
    uid, pid, tid = await thread_for(client)
    d, _ = deps(gateway([EX["3_storm"]]))
    res = await answer(AskRequest(pid, tid, uid, EX["3_storm"]["question"]), d)
    t = res.document["trust"]
    assert t["grade"] in ("A", "B", "C", "D") and t["reasons"]
    # every finding records which checks ran; one with no applicable check stays "unchecked"
    assert all(f.validity.checks for f in res.findings if f.kind == "quantity")
