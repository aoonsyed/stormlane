"""Ranks routes in the order of preference given in the brief."""

from dataclasses import dataclass

from .risk import Risk


@dataclass(frozen=True)
class RouteScore:
    miles_by_level: dict[Risk, float]
    average_risk: float  # mean risk level (0 to 4), weighted by miles
    hours: float

    @property
    def total_miles(self) -> float:
        return sum(self.miles_by_level.values())

    @property
    def passable(self) -> bool:
        return round(self.miles_by_level[Risk.NO_TRAVEL], 1) == 0

    @property
    def sort_key(self) -> tuple:
        """Smaller is better, compared left to right.

        The brief lists Severe miles first. No Travel is worse than Severe, so it is checked
        before everything else. Values are rounded so that a hundredth of a mile of rounding
        noise cannot outrank an hour of driving.
        """
        return (
            round(self.miles_by_level[Risk.NO_TRAVEL], 1),
            round(self.miles_by_level[Risk.SEVERE], 1),
            round(self.miles_by_level[Risk.HIGH], 1),
            round(self.average_risk, 2),
            self.hours,
        )


def score(levels: list[Risk], miles: list[float], hours: float) -> RouteScore:
    by_level = dict.fromkeys(Risk, 0.0)
    for level, length in zip(levels, miles, strict=True):
        by_level[level] += length
    total = sum(miles)
    average = sum(level * length for level, length in by_level.items()) / total if total else 0.0
    return RouteScore(by_level, average, hours)


def rank(scores: list[RouteScore]) -> list[int]:
    """Indices of the routes, best first."""
    return sorted(range(len(scores)), key=lambda i: scores[i].sort_key)


def _hours_text(hours: float) -> str:
    minutes = round(abs(hours) * 60)
    whole, rest = divmod(minutes, 60)
    return f"{whole} h {rest} min" if whole and rest else f"{whole} h" if whole else f"{rest} min"


def _comparison(what: str, best: float, runner_up: float, unit: str = "", digits: int = 0) -> str:
    return f"{what} ({best:.{digits}f}{unit}, next best {runner_up:.{digits}f}{unit})."


def explain(best: RouteScore, others: list[RouteScore]) -> str:
    """Say in a sentence or two why the best route won, naming the rule that decided it."""
    if not best.passable:
        return (
            "Every route crosses No Travel weather. The least bad one still has "
            f"{best.miles_by_level[Risk.NO_TRAVEL]:.0f} miles of it. "
            "Do not drive this trip at this time. Try a later departure."
        )
    if not others:
        return "This is the only route available."

    runner_up = min(others, key=lambda other: other.sort_key)
    same_weather = best.sort_key[:4] == runner_up.sort_key[:4]
    if not any(other.passable for other in others):
        reason = "It is the only route without No Travel weather."
    elif same_weather:
        reason = "Weather risk is the same on the best routes, so the shorter drive wins."
    elif best.sort_key[1] != runner_up.sort_key[1]:
        severe = best.miles_by_level[Risk.SEVERE], runner_up.miles_by_level[Risk.SEVERE]
        reason = _comparison("It has the fewest miles in Severe weather", *severe, unit=" mi")
    elif best.sort_key[2] != runner_up.sort_key[2]:
        high = best.miles_by_level[Risk.HIGH], runner_up.miles_by_level[Risk.HIGH]
        reason = _comparison("It has the fewest miles in High risk weather", *high, unit=" mi")
    else:
        average = best.average_risk, runner_up.average_risk
        reason = _comparison("It has the lowest average risk", *average, digits=2)

    slower_by = best.hours - min(other.hours for other in others)
    if slower_by >= 1 / 60:
        reason += f" It takes {_hours_text(slower_by)} longer than the fastest route."
    elif not same_weather:
        reason += " It is also the fastest."
    return reason
