"""Turns what the routing service offers into three genuinely different routes.

Routing engines often return one or two alternatives, and sometimes near copies of the best one.
Near copies are no help when the goal is to drive around bad weather, so gaps are filled by
routing through major highway junctions on either side of the direct line.
"""

import logging
from concurrent.futures import ThreadPoolExecutor
from math import cos, radians, sin

from .errors import PlannerError
from .geo import Coord, ProximityIndex, bearing, haversine, offset
from .path import RoutePath
from .providers.routing import Osrm, Router, Valhalla

logger = logging.getLogger("planner")

ROUTE_COUNT = 3
MAX_SHARED = 0.80  # two routes sharing more than this are treated as the same route
MAX_TIME_RATIO = 1.35  # longer detours are rarely worth offering, however calm the weather
RELAXED_TIME_RATIO = 1.7  # used only when there are not three routes within the first limit
MAX_BACKTRACK = 0.04  # a detour may retrace this share of itself, for example around an interchange
MAX_DETOUR = 1.35  # straight line detour allowed when choosing a junction
MAX_DETOUR_REQUESTS = 5
LOOSE_SHARED = 0.92  # last resort: routes this similar still differ for a good part of the trip

# Major interstate junctions in the US, used as detour points.
JUNCTIONS: dict[str, Coord] = {
    "Albany": (42.68, -73.83), "Albuquerque": (35.11, -106.63), "Amarillo": (35.19, -101.83),
    "Atlanta": (33.75, -84.39), "Billings": (45.77, -108.49), "Birmingham": (33.52, -86.82),
    "Boise": (43.58, -116.27), "Buffalo": (42.89, -78.79), "Cedar City": (37.68, -113.07),
    "Charlotte": (35.27, -80.85), "Cheyenne": (41.11, -104.85), "Chattanooga": (35.02, -85.27),
    "Chicago": (41.76, -87.63), "Cincinnati": (39.11, -84.53), "Cleveland": (41.45, -81.68),
    "Columbia": (34.05, -81.11), "Columbus": (39.96, -82.98), "Dallas": (32.78, -96.79),
    "Denver": (39.78, -104.99), "Des Moines": (41.65, -93.57), "El Paso": (31.77, -106.44),
    "Fargo": (46.86, -96.84), "Flagstaff": (35.17, -111.67), "Harrisburg": (40.30, -76.82),
    "Houston": (29.78, -95.36), "Indianapolis": (39.76, -86.14), "Jackson": (32.29, -90.17),
    "Jacksonville": (30.33, -81.67), "Kansas City": (39.10, -94.57), "Knoxville": (35.95, -83.99),
    "Las Vegas": (36.17, -115.15), "Little Rock": (34.73, -92.27), "Louisville": (38.25, -85.73),
    "Memphis": (35.15, -90.00), "Minneapolis": (44.96, -93.27), "Mobile": (30.66, -88.12),
    "Nashville": (36.17, -86.77), "New Orleans": (29.97, -90.10), "Oklahoma City": (35.46, -97.49),
    "Omaha": (41.23, -95.96), "Phoenix": (33.46, -112.07), "Pittsburgh": (40.43, -80.03),
    "Portland": (45.53, -122.66), "Raleigh": (35.76, -78.60), "Rapid City": (44.10, -103.21),
    "Reno": (39.53, -119.79), "Richmond": (37.55, -77.43), "Roanoke": (37.32, -79.98),
    "Sacramento": (38.57, -121.50), "Salina": (38.86, -97.65), "Salt Lake City": (40.72, -111.90),
    "San Antonio": (29.43, -98.50), "Scranton": (41.44, -75.62), "Shreveport": (32.49, -93.76),
    "Sioux Falls": (43.61, -96.77), "Spokane": (47.65, -117.42), "Springfield": (37.25, -93.23),
    "St. Louis": (38.63, -90.20), "Toledo": (41.62, -83.55), "Wichita": (37.68, -97.33),
}  # fmt: skip


def shared_fraction(route: RoutePath, other: RoutePath) -> float:
    """How much of `route` runs along `other`."""
    spacing = max(1.0, route.miles / 300)
    index = ProximityIndex(other.sample(spacing / 2), radius_mi=max(1.0, spacing))
    points = route.sample(spacing)
    return sum(index.near(point) for point in points) / len(points)


def backtrack_fraction(route: RoutePath) -> float:
    """How much of `route` passes close to a part of itself driven much earlier or later.

    Routing through a point can produce a pointless "out and back" along the same highway.
    """
    spacing = max(0.5, route.miles / 400)
    points = route.sample(spacing)
    order = {point: i for i, point in enumerate(points)}
    index = ProximityIndex(points, radius_mi=0.6 * spacing)
    apart = 4  # points this close in sequence are simply neighbours on the road
    retraced = sum(
        any(abs(order[other] - i) > apart for other in index.within(p)) for i, p in enumerate(points)
    )
    return retraced / len(points)


def pick_distinct(
    candidates: list[RoutePath], max_ratio: float = MAX_TIME_RATIO, max_shared: float = MAX_SHARED
) -> list[RoutePath]:
    """Fastest first, skipping very slow routes and near copies of ones already chosen."""
    chosen: list[RoutePath] = []
    for route in sorted(candidates, key=lambda r: r.seconds):
        if len(chosen) == ROUTE_COUNT or (chosen and route.seconds > max_ratio * chosen[0].seconds):
            break
        if all(shared_fraction(route, other) <= max_shared for other in chosen):
            chosen.append(route)
    return chosen


def detour_points(
    origin: Coord, destination: Coord, known: list[RoutePath], second_try: bool = False
) -> list[Coord]:
    """Places to route through that are away from the known routes but not far out of the way."""
    direct = haversine(origin, destination)
    if direct < 1:
        return []
    clear_of = ProximityIndex(
        [point for route in known for point in route.sample(max(1.0, route.miles / 200))],
        radius_mi=max(2.0, (0.03 if second_try else 0.06) * direct),
    )

    def detour(point: Coord) -> float:
        return (haversine(origin, point) + haversine(point, destination)) / direct

    junctions = sorted(
        (
            point
            for point in JUNCTIONS.values()
            if detour(point) <= MAX_DETOUR
            and min(haversine(origin, point), haversine(point, destination)) > 0.15 * direct
        ),
        key=detour,
    )
    # Also try points out to each side of the direct line: short trips and places outside the US
    # have no junction in range. The second try stays closer and spreads along the trip.
    sideways = radians(bearing(origin, destination) + 90)
    if second_try:
        places = [(0.33, 0.1), (0.33, -0.1), (0.67, 0.1), (0.67, -0.1), (0.5, 0.08), (0.5, -0.08)]
        junctions = []
    else:
        places = [(0.5, 0.15), (0.5, -0.15), (0.5, 0.28), (0.5, -0.28)]
    offsets = [
        offset(
            (
                origin[0] + along * (destination[0] - origin[0]),
                origin[1] + along * (destination[1] - origin[1]),
            ),
            side * direct * cos(sideways),
            side * direct * sin(sideways),
        )
        for along, side in places
    ]

    points: list[Coord] = []
    for point in junctions + offsets:
        apart = all(haversine(point, other) > 0.12 * direct for other in points)
        if apart and not clear_of.near(point):
            points.append(point)
    return points[:MAX_DETOUR_REQUESTS]


def find_routes(router: Router, origin: Coord, destination: Coord) -> list[RoutePath]:
    offered = router.alternatives(origin, destination)
    chosen = pick_distinct(offered)
    candidates = list(offered)

    def try_via(point: Coord) -> RoutePath | None:
        try:
            route = router.via(origin, point, destination)
            return route if backtrack_fraction(route) <= MAX_BACKTRACK else None
        except PlannerError as exc:
            logger.info("Detour through %s skipped: %s", point, exc.message)
            return None

    # Each step is less strict than the one before, and stops as soon as there are three routes.
    for second_try in (False, True):
        if len(chosen) == ROUTE_COUNT:
            break
        points = detour_points(origin, destination, chosen, second_try)
        with ThreadPoolExecutor(max_workers=3) as pool:
            candidates += [route for route in pool.map(try_via, points) if route]
        chosen = pick_distinct(candidates)
        if len(chosen) < ROUTE_COUNT:
            chosen = pick_distinct(candidates, RELAXED_TIME_RATIO)
    if len(chosen) < ROUTE_COUNT:
        chosen = pick_distinct(candidates, RELAXED_TIME_RATIO, LOOSE_SHARED)

    # Still short, for example on an island with one road: show the near copies after all.
    spare = [route for route in sorted(offered, key=lambda r: r.seconds) if route not in chosen]
    return sorted([*chosen, *spare[: ROUTE_COUNT - len(chosen)]], key=lambda r: r.seconds)


def plan_routes(origin: Coord, destination: Coord, load_lb: float) -> tuple[list[RoutePath], Router]:
    """Three routes from the truck router, or from the general one when that is not possible."""
    if Valhalla.supports(origin, destination):
        router: Router = Valhalla(load_lb)
        try:
            return find_routes(router, origin, destination), router
        except PlannerError as exc:
            if exc.status_code != 502:
                raise
            logger.warning("Truck routing failed, using OSRM instead: %s", exc.message)
    router = Osrm()
    return find_routes(router, origin, destination), router
