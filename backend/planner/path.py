"""A drivable route: its shape, plus where the truck is at any mile and how long that takes."""

from collections.abc import Sequence
from dataclasses import dataclass

from .errors import ProviderError
from .geo import Coord, cumulative_miles, interpolate


@dataclass(frozen=True)
class Stretch:
    """Part of a route driven at one average speed, as reported by the routing service."""

    miles: float
    seconds: float
    road: str = ""


class RoutePath:
    def __init__(self, coords: Sequence[Coord], stretches: Sequence[Stretch]):
        self.coords = list(coords)
        self.stretches = [s for s in stretches if s.miles > 0 or s.seconds > 0]
        self.miles = sum(s.miles for s in self.stretches)
        self.seconds = sum(s.seconds for s in self.stretches)
        if len(self.coords) < 2 or self.miles <= 0:
            raise ProviderError("The routing service sent an empty route. Please try again.")

        # The shape's own length differs slightly from the reported one, so scale it to match.
        shape_miles = cumulative_miles(self.coords)
        scale = self.miles / shape_miles[-1] if shape_miles[-1] else 1.0
        self.coord_miles = [mile * scale for mile in shape_miles]

        self._mile_marks, self._second_marks = [0.0], [0.0]
        for stretch in self.stretches:
            self._mile_marks.append(self._mile_marks[-1] + stretch.miles)
            self._second_marks.append(self._second_marks[-1] + stretch.seconds)
        self._lats = [lat for lat, _ in self.coords]
        self._lons = [lon for _, lon in self.coords]

    def position_at(self, mile: float) -> Coord:
        return (
            interpolate(mile, self.coord_miles, self._lats),
            interpolate(mile, self.coord_miles, self._lons),
        )

    def seconds_at(self, mile: float) -> float:
        """Driving time from the origin to `mile`, using each road's own speed."""
        return interpolate(mile, self._mile_marks, self._second_marks)

    def sample(self, spacing_mi: float) -> list[Coord]:
        count = max(1, round(self.miles / spacing_mi))
        return [self.position_at(self.miles * i / count) for i in range(count + 1)]

    def slice(self, start_mile: float, end_mile: float) -> list[Coord]:
        inner = [
            coord
            for coord, mile in zip(self.coords, self.coord_miles, strict=True)
            if start_mile < mile < end_mile
        ]
        return [self.position_at(start_mile), *inner, self.position_at(end_mile)]

    def main_roads(self, limit: int = 2) -> list[str]:
        """The longest named roads, in the order they are driven."""
        totals: dict[str, float] = {}
        for stretch in self.stretches:
            if stretch.road:
                totals[stretch.road] = totals.get(stretch.road, 0.0) + stretch.miles
        longest = sorted(totals, key=totals.get, reverse=True)[:limit]
        longest = [road for road in longest if totals[road] >= 0.08 * self.miles]
        return [road for road in totals if road in longest]

    @classmethod
    def join(cls, first: "RoutePath", second: "RoutePath") -> "RoutePath":
        return cls(first.coords + second.coords[1:], first.stretches + second.stretches)


def checkpoint_miles(total_miles: float, interval_mi: int) -> list[float]:
    """Origin, every `interval_mi` miles, and the destination.

    A last regular checkpoint within a tenth of an interval of the destination is dropped, so
    the final two are never almost on top of each other.
    """
    marks = []
    mile = 0.0
    while mile < total_miles - interval_mi * 0.1:
        marks.append(mile)
        mile += interval_mi
    return [*(marks or [0.0]), total_miles]


def represented_miles(marks: Sequence[float]) -> list[tuple[float, float]]:
    """The stretch each checkpoint speaks for: halfway to its neighbour on both sides.

    The stretches cover the whole route exactly once, so miles per risk level add up to its length.
    """
    edges = [marks[0], *((a + b) / 2 for a, b in zip(marks, marks[1:], strict=False)), marks[-1]]
    return list(zip(edges, edges[1:], strict=False))
