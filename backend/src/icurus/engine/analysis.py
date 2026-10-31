"""Change analysis with the trust layer applied: naive change, the checks, the partition (R-6) and
the grade. Pure numpy on aligned arrays, so it is deterministic (R-10) and testable offline.

The work is split into stages so that each Confounder check can run as its own Pipeline step
(T-23 to T-30) and report progress: `ChangeState.prepare`, `run_check(id)` per check, `finalize`.
`analyse_change` runs them all in order.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import numpy as np
from scipy import ndimage

from icurus.engine import checks as cc
from icurus.engine.trust import CheckOutcome, grade_reasons, grade_with_caps


@dataclass
class DateInputs:
    """One period's aligned arrays. `index` is NaN where there is no data."""

    index: np.ndarray
    when: date
    scl: np.ndarray | None = None
    green: np.ndarray | None = None
    swir1: np.ndarray | None = None
    sun_zenith: float | None = None
    sun_azimuth: float | None = None
    meta: dict = field(default_factory=dict)


# SCL classes that carry no valid surface reading: no data, defective, cloud shadow, clouds, cirrus, snow
SCL_INVALID = [0, 1, 3, 8, 9, 10, 11]


@dataclass
class ChangeSpec:
    #: "decrease" measures loss (vegetation), "increase" measures gain (water, built-up)
    direction: str = "decrease"
    threshold: float = 0.15
    optical: bool = True
    #: restrict the change to slopes steeper than this (terrain and landslides theme)
    min_slope_deg: float | None = None
    #: drop connected patches smaller than this many pixels (T-16)
    min_patch_px: int = 0
    measure_label: str = "loss"
    #: classification classes masked as no valid data (T-08)
    invalid_classes: list[int] = field(default_factory=lambda: list(SCL_INVALID))
    #: pixels that never count as change (for example permanent water for floods)
    exclude: np.ndarray | None = None


@dataclass
class ChangeOutput:
    masks: dict[str, np.ndarray]
    values: dict
    checks: list[CheckOutcome]
    grade: str
    reasons: dict
    difference: np.ndarray


CHECK_ORDER = ["CC-1", "CC-2", "CC-3", "CC-4", "CC-5", "CC-6", "CC-7", "CC-8"]


class ChangeState:
    """Everything the checks and the partition need, computed once."""

    def __init__(self, a: DateInputs, b: DateInputs, region: np.ndarray, pixel_km2: np.ndarray, spec: ChangeSpec, dem: np.ndarray | None, res: float, region_polygon_km2: float, sensors: list[dict], model: dict | None = None):
        self.a, self.b, self.region, self.pixel_km2, self.spec = a, b, region, pixel_km2, spec
        self.dem, self.res, self.region_polygon_km2, self.sensors, self.model = dem, res, region_polygon_km2, sensors, model
        self.outcomes: dict[str, CheckOutcome] = {}
        self.masks: dict[str, np.ndarray] = {}
        self.explained = np.zeros(region.shape, bool)
        self.by_check: dict[str, np.ndarray] = {}
        self.prepare()

    def prepare(self) -> None:
        a, b, spec, region = self.a, self.b, self.spec, self.region
        invalid = ~np.isfinite(a.index) | ~np.isfinite(b.index)
        if spec.optical and a.scl is not None and b.scl is not None:
            invalid |= np.isin(a.scl, spec.invalid_classes) | np.isin(b.scl, spec.invalid_classes)
        self.valid = region & ~invalid
        self.excluded = region & invalid
        self.diff = np.where(self.valid, b.index - a.index, np.nan)
        with np.errstate(invalid="ignore"):
            down, up = self.diff <= -spec.threshold, self.diff >= spec.threshold
        primary = self.valid & (down if spec.direction == "decrease" else up)
        opposite = self.valid & (up if spec.direction == "decrease" else down)
        if spec.exclude is not None:
            primary &= ~spec.exclude
            opposite &= ~spec.exclude
        self.slope = self.aspect = None
        if self.dem is not None and np.isfinite(self.dem).any():
            self.dem = np.nan_to_num(self.dem, nan=float(np.nanmean(self.dem)))
            self.slope, self.aspect = cc.slope_aspect(self.dem, self.res)
            if spec.min_slope_deg is not None:
                steep = np.degrees(self.slope) > spec.min_slope_deg
                primary &= steep
                opposite &= steep
        if spec.min_patch_px > 1:
            primary = _drop_small(primary, spec.min_patch_px)
            opposite = _drop_small(opposite, spec.min_patch_px)
        self.primary, self.opposite = primary, opposite
        self.stable = self.valid & ~primary & ~opposite

    def _claim(self, check_id: str, flagged: np.ndarray) -> None:
        """Checks claim changed pixels in order (CC-2, then CC-6), so nothing is counted twice."""
        hit = flagged & self.primary & ~self.explained
        self.by_check[check_id] = hit
        self.explained |= hit

    def run_check(self, cid: str) -> CheckOutcome:
        a, b, spec, region = self.a, self.b, self.spec, self.region
        o: CheckOutcome
        if cid == "CC-1":
            if not spec.optical:
                o = CheckOutcome("CC-1", "not_applicable", "Radar sees through clouds, so cloud cannot explain the change.")
            elif a.scl is None:
                o = CheckOutcome("CC-1", "could_not_run", "The scenes have no cloud classification layer, so cloud was not checked.")
            else:
                o, self.masks["cc-1"] = cc.cc1_cloud(a.scl, b.scl, region)
        elif cid == "CC-2":
            if not spec.optical:
                o = CheckOutcome("CC-2", "not_applicable", "Radar shadow and layover are reported with the radar geometry (not yet available for this source).")
            elif self.slope is None:
                o = CheckOutcome("CC-2", "could_not_run", "The elevation model could not be read for this Region, so sun-angle effects on slopes were not checked.")
            elif a.sun_zenith is None or b.sun_zenith is None:
                o = CheckOutcome("CC-2", "could_not_run", "The scenes do not record the sun's position, so sun-angle effects were not checked.")
            else:
                cos_a = cc.cos_incidence(self.slope, self.aspect, a.sun_zenith, a.sun_azimuth)
                cos_b = cc.cos_incidence(self.slope, self.aspect, b.sun_zenith, b.sun_azimuth)
                sh_a = cc.cast_shadow(self.dem, self.res, a.sun_zenith, a.sun_azimuth)
                sh_b = cc.cast_shadow(self.dem, self.res, b.sun_zenith, b.sun_azimuth)
                o, flag = cc.cc2_terrain(self.slope, cos_a, cos_b, sh_a, sh_b, region, self.primary, self.pixel_km2)
                self.masks["cc-2"] = flag
                self._claim("CC-2", flag)
        elif cid == "CC-3":
            o = cc.cc3_season(a.when, b.when)
        elif cid == "CC-4":
            o = cc.cc4_sensor(self.sensors)
        elif cid == "CC-5":
            o = cc.cc5_coverage(self.valid, region)
            self.masks["cc-5"] = self.excluded
        elif cid == "CC-6":
            if not spec.optical:
                o = CheckOutcome("CC-6", "not_applicable", "Snow is not separated in radar backscatter for this method.")
            elif a.green is None or a.swir1 is None or b.green is None or b.swir1 is None:
                o = CheckOutcome("CC-6", "could_not_run", "The green and short-wave infrared bands were not available, so snow was not checked.")
            else:
                t = cc.THRESHOLDS["CC-6"]
                with np.errstate(invalid="ignore"):
                    snow_a = (cc.ndsi(a.green, a.swir1) > t["ndsi"]) | (a.scl == t["scl_class"] if a.scl is not None else False)
                    snow_b = (cc.ndsi(b.green, b.swir1) > t["ndsi"]) | (b.scl == t["scl_class"] if b.scl is not None else False)
                o, snow = cc.cc6_snow(snow_a & region, snow_b & region, self.primary, self.explained, self.pixel_km2)
                self.masks["cc-6"] = snow
                self._claim("CC-6", snow)
        elif cid == "CC-7":
            o = cc.cc7_model(self.model)
        elif cid == "CC-8":
            o = cc.cc8_integrity(self.parts(), region, self.pixel_km2, self.region_polygon_km2)
        else:
            raise ValueError(cid)
        self.outcomes[cid] = o
        return o

    def parts(self) -> dict[str, np.ndarray]:
        return {"unconfounded": self.primary & ~self.explained, "explained": self.explained & self.primary, "opposite": self.opposite, "stable": self.stable, "excluded": self.excluded}

    def finalize(self) -> ChangeOutput:
        for cid in CHECK_ORDER:
            if cid not in self.outcomes:
                self.run_check(cid)
        checks = [self.outcomes[c] for c in CHECK_ORDER]
        region, px = self.region, self.pixel_km2
        km2 = lambda m: float(px[m & region].sum())
        parts = self.parts()
        naive = km2(self.primary)
        unconf = km2(parts["unconfounded"])
        explained_km2 = {cid: km2(m) for cid, m in self.by_check.items()}
        for c in checks:
            if c.id in explained_km2:
                c.explained_km2 = explained_km2[c.id]
        coverage = float(self.valid.sum() / max(region.sum(), 1))
        confounded_share = (naive - unconf) / naive if naive > 0 else 0.0
        grade = grade_with_caps(checks, coverage, confounded_share)
        values = {
            "measure": self.spec.measure_label,
            "direction": self.spec.direction,
            "threshold": self.spec.threshold,
            "before_checks_km2": naive,
            "after_checks_km2": unconf,
            "explained_by_checks_km2": naive - unconf,
            "explained_by_check_km2": explained_km2,
            "opposite_km2": km2(self.opposite),
            "stable_km2": km2(self.stable),
            "no_valid_data_km2": km2(self.excluded),
            "region_km2": float(px[region].sum()),
            "region_polygon_km2": self.region_polygon_km2,
            "coverage": coverage,
            "confounded_share": confounded_share,
            "mean_difference": float(np.nanmean(self.diff)) if np.isfinite(self.diff).any() else None,
            "pixels": {k: int((m & region).sum()) for k, m in parts.items()},
        }
        masks = dict(self.masks)
        masks.update({"primary": self.primary, "unconfounded": parts["unconfounded"], "explained": parts["explained"], "opposite": self.opposite, "excluded": self.excluded, "valid": self.valid})
        return ChangeOutput(masks=masks, values=values, checks=checks, grade=grade, reasons=grade_reasons(checks, coverage, confounded_share, grade), difference=self.diff)


def analyse_change(a: DateInputs, b: DateInputs, region: np.ndarray, pixel_km2: np.ndarray, spec: ChangeSpec, dem: np.ndarray | None, res: float, region_polygon_km2: float, sensors: list[dict], model: dict | None = None) -> ChangeOutput:
    st = ChangeState(a, b, region, pixel_km2, spec, dem, res, region_polygon_km2, sensors, model)
    for cid in CHECK_ORDER:
        st.run_check(cid)
    return st.finalize()


def _drop_small(m: np.ndarray, min_px: int) -> np.ndarray:
    lab, n = ndimage.label(m)
    if n == 0:
        return m
    sizes = np.bincount(lab.ravel())
    keep = sizes >= min_px
    keep[0] = False
    return keep[lab]
