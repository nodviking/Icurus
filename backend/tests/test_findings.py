"""WP-14: findings, formatting (Table 29), lexicons (Table 30), the fact sheet and the answer lint
(ICU-BE-003 §15)."""

from datetime import UTC, datetime

import pytest

from icurus.algorithms.seismic import run_gr_bvalue
from icurus.algorithms.trend import run_sen_slope
from icurus.capabilities.registry import registry
from icurus.db.models import Answer, Thread
from icurus.db.models import Finding as FindingRow
from icurus.db.session import maker
from icurus.findings import lexicons
from icurus.findings.format import fmt, fmt_duration, fmt_latlon, fmt_radec, fmt_time, sci
from icurus.findings.lint import lint_document, lint_finding, lint_text
from icurus.findings.model import FactSheet, Finding
from icurus.findings.pipeline import TaskOutput, process
from tests.helpers import signup

# ---- Table 29, one row at a time ----


@pytest.mark.parametrize(
    ("args", "kw", "value", "range_", "sentence"),
    [
        # uncertainty known (symmetric): 2 significant figures, value to the same decimal place
        ((0.214, "1", {"low": 0.214 - 0.0371, "high": 0.214 + 0.0371, "type": "sd"}), {}, "0.214 ± 0.037", None, "0.214 ± 0.037"),
        # an interval: value at 3 significant figures, bounds at the same decimal place (p. 48 example)
        ((12.84, "km^2", {"low": 11.9, "high": 13.6, "type": "interval_model_threshold"}), {}, "12.8 km²", "11.9 to 13.6 km²", "about 12.8 km² (11.9 to 13.6 km²)"),
        # uncertainty unknown: 3 significant figures
        ((12.8437, "km^2"), {}, "12.8 km²", None, "12.8 km²"),
        # counts: exact integers with thousands separators
        ((1284, "count"), {"noun": "events"}, "1,284 events", None, "1,284 events"),
        # large magnitudes for a general audience: words above one million
        ((8_700_000, "1"), {"audience": "general"}, "8.7 million", None, "8.7 million"),
        # very small physical values: scientific notation with superscripts
        ((3.2e-5, "W/m^2"), {}, "3.2 × 10⁻⁵ W/m²", None, "3.2 × 10⁻⁵ W/m²"),
        ((123456.0, "J"), {"audience": "researcher"}, "1.2 × 10⁵ J", None, "1.2 × 10⁵ J"),
        # percentages: up to one decimal; "about" when rounded heavily
        ((33.333, "percent"), {}, "33.3%", None, "33.3%"),
        ((40.0, "percent"), {}, "40%", None, "40%"),
        ((0.84, "percent"), {}, "0.8%", None, "about 0.8%"),
        # units: SI symbols with human forms; dimensionless indices say "no unit"
        ((21.437, "degC"), {}, "21.4°C", None, "21.4°C"),
        ((0.42, "delta_degC"), {}, "+0.420°C", None, "+0.420°C"),
        ((0.734, "1"), {"audience": "student"}, "0.734", None, "0.734 (no unit)"),
        ((421.3, "km/s"), {}, "421 km/s", None, "421 km/s"),
        # locale: Indian grouping
        ((1234567, "count"), {"locale": "en-IN", "noun": "pixels"}, "12,34,567 pixels", None, "12,34,567 pixels"),
    ],
)
def test_table_29(args, kw, value, range_, sentence):
    d = fmt(*args, **kw)
    assert (d.value, d.range, d.sentence) == (value, range_, sentence)


def test_dates_durations_and_coordinates():
    assert fmt_time(datetime(2024, 5, 10, 17, 0, tzinfo=UTC)) == "10 May 2024, 17:00 UTC"
    assert fmt_duration(2 * 86400 + 6 * 3600 + 120) == "2 days 6 hours"
    assert fmt_duration(3600) == "1 hour"
    assert fmt_latlon(30.555, 79.565) == "30.555° N, 79.565° E" and fmt_latlon(-12.0, -45.5) == "12.000° S, 45.500° W"
    assert fmt_radec(202.4696, 47.1953, "researcher") == "RA 13h 29m 52.7s, Dec +47° 11′ 43″"
    assert fmt_radec(202.4696, 47.1953) == "RA 202.470°, Dec +47.195°"
    assert sci(9.99e-5) == "1.0 × 10⁻⁴"


def test_lexicons():
    assert [lexicons.probability(p) for p in (0.995, 0.95, 0.7, 0.5, 0.2, 0.05)] == ["virtually certain", "very likely", "likely", "about as likely as not", "unlikely", "very unlikely"]
    assert [lexicons.trend_p(p) for p in (0.005, 0.03, 0.2)] == ["very unlikely to be chance", "unlikely to be chance", "no clear trend"]
    assert [lexicons.anomaly_z(z) for z in (0.5, -1.5, 2.5, 3.2)] == ["normal", "unusual", "very unusual", "exceptional"]
    assert [lexicons.noaa_scale(c) for c in ("G1", "G5")] == ["minor", "extreme"] and lexicons.validity("warn") == "with a caveat"


# ---- the pipeline ----


def _sen_output():
    vals = [15 + 0.002 * i for i in range(12 * 60)]
    times = [f"{1960 + i // 12}-{i % 12 + 1:02d}-01T00:00:00Z" for i in range(len(vals))]
    return TaskOutput(registry().by_id("algo.sen_slope"), run_sen_slope([{"times": times, "values": vals, "unit": "degC", "measurand": "temperature"}], {"prewhiten": False}), task_id="t3", ask_index=0, sources=["ERA5 through Open-Meteo"])


def test_pipeline_makes_formatted_ranked_findings():
    fs = process(_sen_output())
    by = {f.title: f for f in fs}
    slope = by["Trend"]
    assert slope.value.unit == "degC/decade" and slope.display.value == "0.240°C per decade"
    assert slope.provenance.tag == "derived" and slope.provenance.capability == "algo.sen_slope" and slope.provenance.task == "t3"
    assert by["Chance the trend is noise"].display.words == "very unlikely to be chance"
    assert fs[0].title == "Trend" and fs[-1].title == "Sample size"  # importance ranks the answer above the method
    for f in fs:
        assert lint_finding(f) == [], f


def test_ingest_rejects_missing_fields():
    out = _sen_output()
    with pytest.raises(Exception, match="quantities"):
        process(TaskOutput(out.capability, {"kind": "trend_estimate"}))


def test_units_are_normalised():
    cap = registry().by_id("algo.heat_index")
    fs = process(TaskOutput(cap, {"quantities": {"peak_heat_index": {"value": 310.15, "unit": "K"}}}))
    assert fs[0].value.unit == "degC" and fs[0].display.value == "37.0°C"


def test_fact_sheet_withholds_failed_findings_and_lists_gaps():
    fs = process(_sen_output())
    from icurus.findings.model import Check, Validity

    bad = fs[1].model_copy(update={"validity": Validity(status="fail", checks=[Check(id="V-06", result="fail", note="fewer than 10 points")])})
    sheet = FactSheet(findings=[fs[0], bad], assumptions=["Baseline 1991 to 2020"], gaps=["No independent source"])
    text = sheet.for_prompt()
    assert f"{{{fs[0].id}}} Trend: 0.240°C per decade [Derived]" in text and bad.id not in text
    assert "Limitations: No independent source" in text


def test_answer_lint():
    fs = process(_sen_output())
    good = {"headline": "Delhi has warmed.", "blocks": [{"type": "paragraph", "text": f"Warming of {{{fs[0].id}}}, {fs[1].display.words}."}]}
    assert lint_document(good, fs) == []
    bad = {"headline": "x", "blocks": [{"type": "paragraph", "text": "The slope is 0.2400001 and p = 3.1e-05 {f_missing}."}]}
    problems = lint_document(bad, [])
    assert any("raw float" in p for p in problems) and any("exponent" in p for p in problems) and any("placeholder" in p for p in problems)
    assert lint_text("1,284 events in 2024, about 12.8 km²") == []
    from icurus.findings.model import Display

    no_unit = fs[0].model_copy(update={"display": Display(value="0.240", sentence="0.240")})
    assert any("no unit" in p for p in lint_finding(no_unit))


async def test_findings_round_trip_through_the_table(client):
    me = await signup(client)
    pid = (await client.post("/projects", json={"name": "Findings"})).json()["id"]
    raw = run_gr_bvalue([{"events": [{"magnitude": m} for m in [2.5, 3.0, 3.5, 2.5, 3.5] * 12]}], {"mc": 2.5})
    fs = process(TaskOutput(registry().by_id("algo.gr_bvalue"), raw, ask_index=1))
    async with maker()() as db:
        th = Thread(project_id=pid, owner_id=me["id"])
        db.add(th)
        await db.flush()
        an = Answer(project_id=pid, thread_id=th.id, mode="base", status="composing")
        db.add(an)
        await db.flush()
        for f in fs:
            db.add(FindingRow(**f.to_row(an.id)))
        await db.commit()
        rows = [await db.get(FindingRow, f.id) for f in fs]
    back = [Finding.from_row(r) for r in rows]
    assert back == fs
    b = next(f for f in back if f.title == "Gutenberg-Richter b-value")
    assert b.display.range and b.value.uncertainty is not None and b.ask_index == 1
