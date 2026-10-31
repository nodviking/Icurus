"""Canonical units and their human symbols (spec p. 48 stage 2, p. 49 Table 29). pint converts
when installed (the `science` extra); the table below covers every unit this code base emits."""

from __future__ import annotations

# (from, to): factor and offset, to = from * factor + offset
CONVERSIONS: dict[tuple[str, str], tuple[float, float]] = {
    ("K", "degC"): (1.0, -273.15),
    ("degF", "degC"): (5 / 9, -32 * 5 / 9),
    ("km/h", "m/s"): (1 / 3.6, 0.0),
    ("m^2", "km^2"): (1e-6, 0.0),
    ("ha", "km^2"): (0.01, 0.0),
    ("km2", "km^2"): (1.0, 0.0),
    ("m", "km"): (1e-3, 0.0),
    ("mm", "m"): (1e-3, 0.0),
}
CANONICAL = {"K": "degC", "degF": "degC", "km/h": "m/s", "m^2": "km^2", "ha": "km^2", "km2": "km^2"}

SYMBOLS = {
    "km^2": "km²", "m^2": "m²", "degC": "°C", "delta_degC": "°C", "W/m^2": "W/m²", "ug/m^3": "µg/m³", "mg/m^3": "mg/m³",
    "1/km^2": "per km²", "1/cm^3": "per cm³", "percent": "%", "deg": "°", "earth_radius": "Earth radii", "day": "days",
    "count/month": "per month", "degC/decade": "°C per decade", "delta_degC/decade": "°C per decade", "mm/yr": "mm per year",
}  # fmt: skip
NO_UNIT = {"1", "", "category", "count"}


def convert(value: float, unit: str, to: str) -> float:
    if unit == to:
        return value
    if (unit, to) in CONVERSIONS:
        f, o = CONVERSIONS[(unit, to)]
        return value * f + o
    try:
        import pint

        u = pint.UnitRegistry()
        return u.Quantity(value, unit).to(to).magnitude
    except Exception as e:
        raise ValueError(f"cannot convert {unit} to {to}") from e


def normalise(value: float, unit: str) -> tuple[float, str]:
    to = CANONICAL.get(unit)
    return (convert(value, unit, to), to) if to else (value, unit)


def symbol(unit: str) -> str:
    if unit in SYMBOLS:
        return SYMBOLS[unit]
    if "/" in unit and unit.split("/")[0] in SYMBOLS:
        a, b = unit.split("/", 1)
        return f"{SYMBOLS[a]} per {b}"
    return unit.replace("^2", "²").replace("^3", "³")
