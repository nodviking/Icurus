"""Layer 1, Understand (ICU-VIS-001 §5.1): a fixed set of slots read from the question and the
Project context. The model only extracts; deterministic code resolves places and defaults."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from icurus.orchestrator.llm import llm


class PeriodSlot(BaseModel):
    label: Literal["before", "after", "single"] = "single"
    year: int | None = Field(None, ge=1984, le=2100)
    start: str | None = Field(None, description="ISO date when the user gave an exact start")
    end: str | None = Field(None, description="ISO date when the user gave an exact end")
    season: Literal["spring", "summer", "monsoon", "autumn", "post_monsoon", "winter", "dry", "wet"] | None = None
    text: str = ""


class Understanding(BaseModel):
    in_scope: bool = Field(description="True only for land-surface questions about vegetation, water and floods, terrain and landslides, or urban growth")
    scope_reason: str = Field("", description="If out of scope: what ICURUS cannot do, in one sentence, with no numbers")
    nearest_themes: list[Literal["vegetation", "water", "terrain", "urban"]] = Field(default_factory=list)
    intent: Literal["change_quantification", "current_state", "time_series", "comparison", "method_explanation"] = "change_quantification"
    theme: Literal["vegetation", "water", "terrain", "urban"] = "vegetation"
    place_text: str = Field("", description="The place exactly as the user wrote it, without words like 'around'")
    region_name_match: str = Field("", description="Name of an existing Project Region the question refers to, if any")
    around: bool = Field(False, description="True if the user said around, near, surroundings or similar")
    buffer_km: float | None = Field(None, ge=0, le=100, description="Only if the user gave an explicit distance")
    periods: list[PeriodSlot] = Field(default_factory=list)
    index: Literal["NDVI", "EVI", "NBR", "NDWI", "MNDWI", "NDBI"] | None = None
    threshold: float | None = Field(None, description="Only if the user gave an explicit index threshold")
    sources: list[Literal["sentinel-2-l2a", "landsat-c2-l2", "sentinel-1-rtc"]] = Field(default_factory=list, description="Only sources the user asked for explicitly")
    max_cloud: float | None = Field(None, ge=0, le=100)
    min_slope_deg: float | None = Field(None, ge=0, le=60)
    title: str = Field("", description="A short title for the Result, 2 to 4 words, e.g. 'Vegetation change'")


SYSTEM = """You are the Understand step of ICURUS, a research workspace for satellite data of the land surface.
Extract the slots of the user's question. Do not answer it and never state numbers about the world.
Scope (D-2): vegetation (loss, gain, burn), water and floods (lake or river extent, flood extent),
terrain and landslides (fresh slope scars), urban growth (built-up area). Satellite data of the land surface only.
Out of scope: astronomy, seismology, space weather, planets, weather forecasts, people, general knowledge.
Rules:
- in_scope=false for anything outside the scope; then fill scope_reason and nearest_themes.
- A flood question is theme "water". Radar (Sentinel-1) only if the user mentions radar, SAR or clouds/monsoon.
- Two years or two dates mean intent change_quantification with periods labelled before and after.
- 'since 2016' means before=2016 and after=the current year.
- Leave a slot empty when the user did not say it; ICURUS fills safe defaults and lists them as assumptions.
- region_name_match only when the place clearly names one of the existing Regions listed in the context."""


def understand(question: str, context: dict) -> Understanding:
    regions = ", ".join(context.get("regions", [])) or "none"
    results = ", ".join(context.get("results", [])) or "none"
    user = f"Today is {date.today().isoformat()}.\nExisting Regions in this Project: {regions}.\nRecent Results: {results}.\n{('Region chip attached: ' + context['chip']) if context.get('chip') else ''}\nQuestion: {question}"
    return llm().structured(SYSTEM, user, Understanding, "understand")
