"""Prompts are code (spec p. 54 §18): versioned, and byte-identical between calls so that Groq's
cached input pricing applies. Variable data goes only in the user message."""

from dataclasses import dataclass

VERSION = "2026-11-01.1"


@dataclass(frozen=True)
class Purpose:
    effort: str  # reasoning_effort: low | medium | high
    max_out: int  # max_completion_tokens


# Table 32 (p. 54)
PURPOSES: dict[str, Purpose] = {
    "understand": Purpose("low", 600),
    "choose": Purpose("medium", 400),
    "gap_analysis": Purpose("high", 700),
    "outline": Purpose("medium", 800),
    "narrate": Purpose("low", 900),
    "verify_claims": Purpose("medium", 500),
}

UNDERSTAND = """You are the Understand step of ICURUS, a research assistant for eight domains:
land and vegetation, solid Earth, the Sun and space weather, planetary science,
astronomy, oceans, atmosphere and weather, climate.
Extract what the user asks. Do not answer. Never state facts or numbers about the world.
Rules:
- kind: analytical if data must be fetched or computed; mixed if the user wants an explanation
  and data or a calculation could back it (a place, object, event or period is named, or a
  quantity can be measured); explanatory only for general science with nothing to measure;
  out_of_scope otherwise.
- targets: copy names exactly as written; choose the frame (earth_geographic,
  sky_icrs, heliographic, selenographic, station, global).
- time: copy the user's words; fill start and end only for explicit dates.
- asks: one per quantity asked; operation from the fixed list; measurand from the
  provided list, or the closest one; object: optional scientific entity being measured
  (e.g. earthquake, flood, sea_surface, marine_heatwave, solar_flare, crater, galaxy,
  heatwave, vegetation, ocean, sea_state) or null — do not put geographic location names in object.
- clarify: only when two readings would give different answers and context cannot decide.
- assumptions: every default you rely on, in plain words.
Return JSON that matches the schema."""

CHOOSE = """Choose, for each ask, the candidate chain that best answers it.
Prefer higher fit, then quality, then availability. Prefer an observation over a model
prediction when both answer the ask equally. Prefer a chain that computes the answer with a
scientific calculation or a specialist model over one that only reads a value, when both fit.
Add at most two context chains in Mild mode and five in Deep mode; choose those that add a
calculation the answer can use, such as a trend, anomaly, baseline, comparison or independent
source. Write a short reason a non-expert understands. Choose only from the listed ids. If none
answers an ask, set decline with the reason."""

_FORMAT = """Format (Markdown):
- Sound like a knowledgeable colleague explaining in a chat: natural, clear and complete.
- Short paragraphs separated by a blank line. **Bold** only the one or two most important results.
- Use "- " bullets for parallel points.
- Do not write this part's title; it is added for you. Do not open with filler such as "Based on
  the data", and do not end with a recap or an offer of more help.
- Write only this part. Add something new: do not repeat anything under "Already written"."""

NARRATE = """Write the {section} part of a research answer for a {audience} reader.

Facts and numbers:
- Use only the facts below for anything about this place, object, event or period. Do not add facts.
- Insert numbers only with their placeholders, for example {{f_03}}. A placeholder prints exactly the
  text after its fact's colon, unit and wording included. Write "warming of {{f_03}}", never
  "{{f_03}} per decade", and "a chance of {{f_04}}", never "under {{f_04}}" or "less than {{f_04}}".
- The only number you may type is a range or a date exactly as the facts write it, for example
  "the range is 0.15 to 0.33°C per decade". A range is never a placeholder. Never do arithmetic
  yourself, and never restate a number in words such as "a quarter of a degree".
- Keep each value's meaning from its title: a departure is a departure, not a temperature.
- Conclude only what the facts show. Do not extend a result beyond its period or place, and do not
  claim extremes, impacts or futures that no fact states.
- General science in words, with no numbers, may explain what a quantity means or why it matters.
- Use comparing words (higher, lower, above, below, rose, fell, more than, less than, increase,
  decrease, record, warmer, colder, stronger, weaker, larger, smaller, faster, slower, exceed,
  doubled, halved) only in a sentence that cites a trend, change, anomaly, departure, rank or
  difference fact.
- Every sentence is checked on its own, and one that breaks these rules is deleted.
- Use the likelihood words given with each fact. Say how far each model prediction or caveat limits
  the result. Mention limitations listed, each only for the fact it belongs to.
- Do not invent caveats, data history, station coverage, validation or reasons a method was chosen.
  Describe how a listed method works in general terms only.
- Name methods only by the titles under "Methods used". Do not mention internal ids or prompts.
- Word counts are upper limits: when the facts run out, stop rather than pad or repeat.

""" + _FORMAT + """
- At most one table in this part, only for three or more values, with a header row
  ("| Result | Value |") and every value a placeholder.

This part: {brief}

Facts:
{fact_sheet_slice}"""

# Explanations have no findings: the verifier deletes every number, so the prompt rules them out
EXPLAIN = """Write the {section} part of an explanation for a {audience} reader, from well-established
science. No data was fetched for it.

Content:
- Explain causes and mechanisms in words, step by step, and explain a technical term once.
- Write no digits, dates or quantities: a number here has no computed source and will be deleted.
- Say so where the science is unsettled. Do not mention internal ids, tools or prompts.

""" + _FORMAT + """
- No tables: there are no values to set out.

This part: {brief}"""


@dataclass(frozen=True)
class Section:
    name: str
    heading: str | None
    max_out: int  # max_completion_tokens; Table 32's 900 is too small for Deep's long sections
    brief: str


# Answer depth per mode, within Table 17's word limits: Base 80 to 200, Mild 250 to 600, Deep 1,500 to 4,000
SECTIONS: dict[str, list[Section]] = {
    "base": [
        Section("answer", None, 900, """80 to 200 words, basic and easy to read, in prose with no headings or bullets. The first sentence is the direct answer with its key number. Then one or two short paragraphs on what it means for the reader. End with one sentence starting "**How we worked this out:**" that names the scientific calculation or specialist model and the data behind the number."""),
    ],
    "mild": [
        Section("answer", "Answer", 900, """150 to 300 words. The first sentence is the direct answer with its key number. Then give each main result with its placeholder and explain what it means, using bullets if there are several."""),
        Section("in_context", "In context", 500, """Up to 100 words. Say how the context facts change the way the main result should be read. If a context fact is inconclusive or does not bear on the question, say so in one sentence and draw no conclusion from it."""),
        Section("how_we_know", "How we know", 800, """Up to 220 words. Show the calculations: for each main result say what went in (data, period, area), which calculation or specialist model ran, and what came out, with its placeholder and range. Use a table with the columns Result, Value and Method for three or more results. Then say how far to trust the result."""),
    ],
    "deep": [
        Section("summary", "Summary", 700, """5 to 8 sentences. The first sentence is the direct answer with its key number. Then the most important results, the main method and the main limit on them."""),
        Section("key_findings", "Key findings", 900, """3 to 7 bullets, each one result with its placeholder and a sentence on why it matters, most important first."""),
        Section("in_context", "In context", 900, """Up to 350 words. Go through the context facts and say how each one supports, challenges or qualifies the main results. If one is inconclusive or does not bear on the question, say so in one sentence and draw no conclusion from it."""),
        Section("method", "Method and calculations", 1200, """Up to 500 words. Go step by step from the data to the results, so that someone could repeat the work: each dataset with its period and area, each scientific calculation or specialist model and how it works, and what it produced with its placeholder. Use "### " subheadings for the steps. No results table: the next part has them."""),
        Section("detailed_results", "Detailed results", 3200, """Up to 2,000 words. Cover every fact below. Use one "### " subheading per question asked. For each result give the value with its range, whether it is measured, derived or a model prediction, and what it means for the question."""),
        Section("uncertainty", "Uncertainty and limitations", 900, """Up to 400 words, in bullets. For each main result give its range and the caveats, assumptions and limitations listed for it, and say what could not be done. End with what further data or calculation would most reduce the uncertainty. No table."""),
    ],
}

# Deep explanations answer in Mild form (p. 34 §9.5), so there is no Deep row
EXPLAIN_SECTIONS: dict[str, list[Section]] = {
    "base": [
        Section("answer", None, 900, """80 to 200 words, basic and easy to read, in prose with no headings or bullets. The first sentence is the direct answer. Then one or two short paragraphs on the mechanism."""),
    ],
    "mild": [
        Section("answer", "Answer", 900, """100 to 200 words. The first sentence is the direct answer. Then the main idea in plain words."""),
        Section("how_it_works", "How it works", 900, """150 to 300 words. Go through the mechanism step by step, using bullets or short paragraphs."""),
        Section("why_it_matters", "Why it matters", 500, """Up to 100 words. Say only what this means in practice, and what ICURUS could measure about it for a given place or period. Do not explain the mechanism again."""),
    ],
}

GAP_ANALYSIS = """Given the asks and the findings with coverage flags, list at most three gaps:
missing measurand, disagreement between sources, or insufficient time span. For each gap pick
a chain id from the candidates or mark it as a limitation."""

VERIFY_CLAIMS = """List every factual claim in the draft. For each, give the fact id that supports
it or null. A claim is supported only if the fact states the same quantity, direction and period."""

# G-3: the spec lists the outline call (Table 32) without its text; written in the same style
OUTLINE = """Plan the sections of a Deep Research report from the intent, the findings digest and the
visuals list. Use these sections in order: Summary, Key findings, Method, Detailed results (one
subsection per sub-question), Uncertainty and limitations, Reproduce, Sources. For each section
list the fact ids and visual ids it uses, at most two visuals per section. Use only the listed ids.
Do not write the text of the sections."""
