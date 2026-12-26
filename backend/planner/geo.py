"""Small geometry helpers. Coordinates are (lat, lon) tuples in degrees, distances in miles."""

from bisect import bisect_right
from collections.abc import Iterable, Sequence
from math import asin, atan2, cos, degrees, floor, hypot, radians, sin, sqrt

Coord = tuple[float, float]

EARTH_RADIUS_MI = 3958.8
MILES_PER_DEGREE = 69.0
METERS_PER_MILE = 1609.344


def haversine(a: Coord, b: Coord) -> float:
    lat1, lat2 = radians(a[0]), radians(b[0])
    half_lat, half_lon = (lat2 - lat1) / 2, radians(b[1] - a[1]) / 2
    h = sin(half_lat) ** 2 + cos(lat1) * cos(lat2) * sin(half_lon) ** 2
    return 2 * EARTH_RADIUS_MI * asin(min(1.0, sqrt(h)))


def offset(point: Coord, miles_north: float, miles_east: float) -> Coord:
    lat = point[0] + miles_north / MILES_PER_DEGREE
    return lat, point[1] + miles_east / (MILES_PER_DEGREE * cos(radians(point[0])))


def bearing(a: Coord, b: Coord) -> float:
    """Approximate compass bearing from a to b, good enough for offsetting points."""
    north = b[0] - a[0]
    east = (b[1] - a[1]) * cos(radians((a[0] + b[0]) / 2))
    return degrees(atan2(east, north)) % 360


def decode_polyline(encoded: str, precision: int = 6) -> list[Coord]:
    """Decode a Google style encoded polyline (Valhalla and OSRM use six decimals)."""
    factor = 10**precision
    coords: list[Coord] = []
    index = lat = lon = 0
    while index < len(encoded):
        deltas = []
        for _ in range(2):
            shift = result = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            deltas.append(~(result >> 1) if result & 1 else result >> 1)
        lat += deltas[0]
        lon += deltas[1]
        coords.append((lat / factor, lon / factor))
    return coords


def cumulative_miles(coords: Sequence[Coord]) -> list[float]:
    total, result = 0.0, [0.0]
    for previous, current in zip(coords, coords[1:], strict=False):
        total += haversine(previous, current)
        result.append(total)
    return result


def interpolate(x: float, xs: Sequence[float], ys: Sequence[float]) -> float:
    """Piecewise linear interpolation, clamped to the ends. `xs` must not decrease."""
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    i = bisect_right(xs, x)
    span = xs[i] - xs[i - 1]
    fraction = (x - xs[i - 1]) / span if span else 0.0
    return ys[i - 1] + fraction * (ys[i] - ys[i - 1])


def simplify(coords: Sequence[Coord], tolerance_mi: float) -> list[int]:
    """Douglas Peucker line simplification. Returns the indices of the points to keep."""
    if len(coords) < 3:
        return list(range(len(coords)))
    scale = cos(radians(coords[len(coords) // 2][0]))
    points = [(lon * scale * MILES_PER_DEGREE, lat * MILES_PER_DEGREE) for lat, lon in coords]
    keep = {0, len(points) - 1}
    stack = [(0, len(points) - 1)]
    while stack:
        start, end = stack.pop()
        (x1, y1), (x2, y2) = points[start], points[end]
        dx, dy = x2 - x1, y2 - y1
        length_sq = dx * dx + dy * dy
        worst, worst_index = tolerance_mi, None
        for i in range(start + 1, end):
            x, y = points[i]
            t = 0.0 if not length_sq else max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / length_sq))
            distance = hypot(x - x1 - t * dx, y - y1 - t * dy)
            if distance > worst:
                worst, worst_index = distance, i
        if worst_index is not None:
            keep.add(worst_index)
            stack += [(start, worst_index), (worst_index, end)]
    return sorted(keep)


class ProximityIndex:
    """Finds points within `radius_mi` of a place quickly, using a grid of buckets."""

    def __init__(self, points: Iterable[Coord], radius_mi: float):
        self.radius_mi = radius_mi
        self._lat_size = radius_mi / MILES_PER_DEGREE
        points = list(points)
        # Longitude degrees are narrowest at the highest latitude; size buckets for that.
        max_lat = min(max((abs(lat) for lat, _ in points), default=0.0) + 2 * self._lat_size, 85.0)
        self._lon_size = self._lat_size / cos(radians(max_lat))
        self._buckets: dict[tuple[int, int], list[Coord]] = {}
        for point in points:
            self._buckets.setdefault(self._key(point), []).append(point)

    def _key(self, point: Coord) -> tuple[int, int]:
        return floor(point[0] / self._lat_size), floor(point[1] / self._lon_size)

    def within(self, point: Coord) -> list[Coord]:
        row, col = self._key(point)
        return [
            other
            for r in (row - 1, row, row + 1)
            for c in (col - 1, col, col + 1)
            for other in self._buckets.get((r, c), ())
            if haversine(point, other) <= self.radius_mi
        ]

    def near(self, point: Coord) -> bool:
        return bool(self.within(point))
