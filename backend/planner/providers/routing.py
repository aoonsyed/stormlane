"""Routing services. Both return `RoutePath`s, so the rest of the app does not care which was used.

* Valhalla (primary) routes for trucks: it knows weight, height and length limits. The public
  server refuses trips whose points are more than 1,500 km apart in a straight line.
* OSRM (fallback) has no such limit, but routes for cars. It is used for coast to coast trips
  or when Valhalla is down, and the driver is told.
"""

import json
import re
from collections.abc import Sequence
from typing import Protocol

from django.conf import settings

from ..errors import PlannerError
from ..geo import METERS_PER_MILE, Coord, decode_polyline, haversine
from ..path import RoutePath, Stretch
from .http import UpstreamError, get_json

LB_PER_METRIC_TON = 2204.62
EMPTY_TRUCK_LB = 35_000  # typical tractor and dry van trailer
US_ROAD = re.compile(r"^(I|US)[ -]?(\d+)\b")

NO_ROUTE = "No drivable route was found between these places. Check that both are reachable by road."


def road_name(names: Sequence[str]) -> str:
    """Pick the interstate or US highway from a road's names, without direction ("I 55 South")."""
    for prefix in ("I", "US"):
        for name in names:
            match = US_ROAD.match(name)
            if match and match[1] == prefix:
                return f"{match[1]} {match[2]}"
    return names[0] if names else ""


class Router(Protocol):
    name: str
    for_trucks: bool

    def alternatives(self, origin: Coord, destination: Coord) -> list[RoutePath]: ...

    def via(self, origin: Coord, middle: Coord, destination: Coord) -> RoutePath: ...


class Valhalla:
    name = "Valhalla truck routing"
    for_trucks = True
    max_miles = 920  # the server's limit is 1,500 km (932 miles); leave a margin

    def __init__(self, load_lb: float):
        self.costing_options = {
            "truck": {
                "weight": round((EMPTY_TRUCK_LB + load_lb) / LB_PER_METRIC_TON, 2),
                "height": 4.11,
                "width": 2.6,
                "length": 21.64,
            }
        }

    @classmethod
    def supports(cls, origin: Coord, destination: Coord) -> bool:
        return haversine(origin, destination) <= cls.max_miles

    def alternatives(self, origin: Coord, destination: Coord) -> list[RoutePath]:
        body = self._request([self._point(origin), self._point(destination)], alternates=2)
        trips = [body["trip"], *(alternate["trip"] for alternate in body.get("alternates", []))]
        return [self._parse(trip) for trip in trips]

    def via(self, origin: Coord, middle: Coord, destination: Coord) -> RoutePath:
        # Snap the detour point to a highway, otherwise the truck visits a random side street.
        snap = {"search_cutoff": 40_000, "search_filter": {"min_road_class": "trunk"}}
        start, end = self._point(origin), self._point(destination)
        if haversine(origin, middle) + haversine(middle, destination) <= self.max_miles:
            through = {**self._point(middle), **snap, "type": "through"}
            return self._parse(self._request([start, through, end])["trip"])
        # Too long for one request, so drive it as two.
        stop = {**self._point(middle), **snap}
        return RoutePath.join(
            self._parse(self._request([start, stop])["trip"]),
            self._parse(self._request([stop, end])["trip"]),
        )

    @staticmethod
    def _point(coord: Coord) -> dict:
        return {"lat": round(coord[0], 6), "lon": round(coord[1], 6)}

    def _request(self, locations: list[dict], alternates: int = 0) -> dict:
        query = {
            "locations": locations,
            "costing": "truck",
            "costing_options": self.costing_options,
            "alternates": alternates,
            "units": "miles",
            "directions_type": "maneuvers",
        }
        # No spaces: in a web address they become "+", which the public server cannot read.
        text = json.dumps(query, separators=(",", ":"))
        try:
            return get_json("The truck routing service", f"{settings.VALHALLA_URL}/route", {"json": text})
        except UpstreamError as exc:
            if exc.body.get("error_code") in (171, 442):  # nothing nearby, or no path
                raise PlannerError(NO_ROUTE) from exc
            raise

    @staticmethod
    def _parse(trip: dict) -> RoutePath:
        coords: list[Coord] = []
        stretches: list[Stretch] = []
        for leg in trip["legs"]:
            shape = decode_polyline(leg["shape"])
            coords += shape if not coords else shape[1:]
            stretches += [
                Stretch(step["length"], step["time"], road_name(step.get("street_names", [])))
                for step in leg["maneuvers"]
            ]
        return RoutePath(coords, stretches)


class Osrm:
    name = "OSRM road routing"
    for_trucks = False

    def alternatives(self, origin: Coord, destination: Coord) -> list[RoutePath]:
        return self._request([origin, destination], alternatives=3)

    def via(self, origin: Coord, middle: Coord, destination: Coord) -> RoutePath:
        return self._request([origin, middle, destination])[0]

    def _request(self, points: list[Coord], alternatives: int = 0) -> list[RoutePath]:
        path = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in points)
        params = {
            "alternatives": alternatives or "false",
            "overview": "full",
            "geometries": "polyline6",
            "steps": "true",
        }
        try:
            body = get_json(
                "The routing service", f"{settings.OSRM_URL}/route/v1/driving/{path}", params, timeout=30
            )
        except UpstreamError as exc:
            if exc.body.get("code") in ("NoRoute", "NoSegment"):
                raise PlannerError(NO_ROUTE) from exc
            raise
        return [self._parse(route) for route in body["routes"]]

    @staticmethod
    def _parse(route: dict) -> RoutePath:
        stretches = [
            Stretch(
                step["distance"] / METERS_PER_MILE,
                step["duration"],
                road_name([ref.strip() for ref in step.get("ref", "").split(";") if ref.strip()]),
            )
            for leg in route["legs"]
            for step in leg["steps"]
        ]
        return RoutePath(decode_polyline(route["geometry"]), stretches)
