"""Weather risk rules from the brief. This is the only place thresholds are defined.

Boundary choices, where the brief's ranges touch or leave gaps:
  * Lower bounds are inclusive, so rain of exactly 0.25 in/hr is High, and wind of
    34.6 mph (between "25 to 34" and "35 to 44") stays Moderate until it reaches 35.
  * "No Travel" for rain and snow is strictly greater than 1.00 and 3.0 in/hr, as written.
    For wind it is 55 mph or more, as written.
  * Load limits are strict: exactly 30,000 lb or 40,000 lb does not trigger the load rule.
"""

from dataclasses import dataclass, field
from enum import IntEnum


class Risk(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4


# Value at which Moderate, High, Severe and No Travel begin.
WIND_MPH = (25.0, 35.0, 45.0, 55.0)
RAIN_IN_HR = (0.10, 0.25, 0.50, 1.00)
SNOW_IN_HR = (0.5, 1.0, 2.0, 3.0)
THRESHOLDS = {"wind": WIND_MPH, "rain": RAIN_IN_HR, "snow": SNOW_IN_HR}

HEAVY_LOAD_LB = 30_000  # above this, Severe wind becomes No Travel
VERY_HEAVY_LOAD_LB = 40_000  # above this, High wind becomes Severe


@dataclass(frozen=True)
class Assessment:
    level: Risk
    index: float
    """Level plus how far the value sits towards the next one, so int(index) == level."""
    drivers: list[str] = field(default_factory=list)
    """Conditions that set the level: "wind", "rain" and / or "snow". Empty when Low."""
    load_adjusted: bool = False
    """True when the load rule, not the wind alone, set the level."""


def _grade(value: float, limits: tuple[float, ...], top_is_exclusive: bool) -> tuple[Risk, float]:
    """Return the level and the fraction (0 to just under 1) of the way to the next level."""
    level = sum(value >= limit for limit in limits)
    if level == Risk.NO_TRAVEL:
        if top_is_exclusive and value == limits[-1]:
            return Risk.SEVERE, 0.999
        return Risk.NO_TRAVEL, 0.0
    low = limits[level - 1] if level else 0.0
    fraction = (value - low) / (limits[level] - low)
    return Risk(level), min(max(fraction, 0.0), 0.999)


def _wind_with_load(level: Risk, load_lb: float) -> Risk:
    if level == Risk.SEVERE and load_lb > HEAVY_LOAD_LB:
        return Risk.NO_TRAVEL
    if level == Risk.HIGH and load_lb > VERY_HEAVY_LOAD_LB:
        return Risk.SEVERE
    return level


def assess(wind_mph: float, rain_in_hr: float, snow_in_hr: float, load_lb: float) -> Assessment:
    """Classify one place and time. The worst single condition decides the level."""
    base_wind, wind_fraction = _grade(wind_mph, WIND_MPH, top_is_exclusive=False)
    wind = _wind_with_load(base_wind, load_lb)
    if wind == Risk.NO_TRAVEL:
        wind_fraction = 0.0

    grades = {
        "wind": (wind, wind_fraction),
        "rain": _grade(rain_in_hr, RAIN_IN_HR, top_is_exclusive=True),
        "snow": _grade(snow_in_hr, SNOW_IN_HR, top_is_exclusive=True),
    }
    level = max(grade[0] for grade in grades.values())
    return Assessment(
        level=level,
        index=round(max(grade + fraction for grade, fraction in grades.values()), 3),
        drivers=[name for name, (grade, _) in grades.items() if grade == level] if level else [],
        load_adjusted=wind != base_wind and wind == level,
    )
