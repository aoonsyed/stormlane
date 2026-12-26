import pytest

from planner.alternatives import (
    backtrack_fraction,
    detour_points,
    find_routes,
    pick_distinct,
    shared_fraction,
)
from planner.errors import PlannerError
from planner.geo import haversine
from planner.path import RoutePath, Stretch

START, END = (40.0, -100.0), (40.0, -95.0)


def road(bend, mph=60):
    """From START to END, bowed north by `bend` degrees."""
    coords = [(40 + bend * (1 - abs(i / 50 - 1)), -100 + i * 0.05) for i in range(101)]
    miles = sum(haversine(a, b) for a, b in zip(coords, coords[1:], strict=False))
    return RoutePath(coords, [Stretch(miles, miles / mph * 3600)])


class FakeRouter:
    name, for_trucks = "fake", True

    def __init__(self, offered, detour=None):
        self.offered, self.detour, self.asked = offered, detour, []

    def alternatives(self, origin, destination):
        return self.offered

    def via(self, origin, middle, destination):
        self.asked.append(middle)
        if self.detour is None:
            raise PlannerError("no road")
        return self.detour(middle)


def test_near_copies_are_not_counted_as_alternatives():
    assert shared_fraction(road(0), road(0.005)) == 1
    assert len(pick_distinct([road(0), road(0.005), road(1)])) == 2


def test_very_slow_detours_are_left_out():
    assert len(pick_distinct([road(0), road(1, mph=30)])) == 1


def test_missing_routes_are_filled_with_detours():
    router = FakeRouter([road(0), road(0.005)], detour=lambda p: road(p[0] - 40))
    routes = find_routes(router, START, END)
    assert len(routes) == 3
    assert routes == sorted(routes, key=lambda r: r.seconds)
    assert all(shared_fraction(a, b) < 0.8 for a in routes for b in routes if a is not b)


def test_no_detours_are_requested_when_three_routes_exist():
    router = FakeRouter([road(0), road(1), road(-1)])
    assert len(find_routes(router, START, END)) == 3
    assert router.asked == []


def test_near_copies_are_shown_when_there_is_no_other_road():
    assert len(find_routes(FakeRouter([road(0), road(0.005)]), START, END)) == 2


def test_detour_points_avoid_known_routes_and_stay_in_reach():
    known = [road(0)]
    points = detour_points(START, END, known)
    direct = haversine(START, END)
    assert points
    for point in points:
        assert all(haversine(point, on_road) > 0.05 * direct for on_road in known[0].coords)
        assert haversine(START, point) + haversine(point, END) < 1.4 * direct


def test_out_and_back_detours_are_rejected():
    out = [(40 + i * 0.02, -97.5) for i in range(1, 40)]
    west = [(40, -100 + i * 0.05) for i in range(51)]
    east = [(40, -97.5 + i * 0.05) for i in range(1, 51)]
    spur = RoutePath([*west, *out, *reversed(out), *east], [Stretch(360, 21600)])
    assert backtrack_fraction(spur) > 0.2
    assert backtrack_fraction(road(1)) == 0
    router = FakeRouter([road(0)], detour=lambda p: spur)
    assert len(find_routes(router, START, END)) == 1


def test_a_second_closer_search_finds_the_third_route():
    # Nothing beyond half a degree north or south has a road; the second try looks closer in.
    def detour(point):
        if abs(point[0] - 40) > 0.5:
            raise PlannerError("no road")
        return road(2 * (point[0] - 40))

    assert len(find_routes(FakeRouter([road(0)], detour), START, END)) == 3


def test_truck_requests_contain_no_spaces(monkeypatch):
    # The public Valhalla server answers "Failed to parse json request" when spaces arrive as "+".
    from planner.errors import ProviderError
    from planner.providers import routing

    sent = []

    def capture(service, url, params):
        sent.append(params["json"])
        raise routing.UpstreamError("stop here")

    monkeypatch.setattr(routing, "get_json", capture)
    with pytest.raises(ProviderError):
        routing.Valhalla(40_000).alternatives(START, END)
    assert " " not in sent[0]
