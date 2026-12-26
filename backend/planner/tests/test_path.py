import pytest

from planner.errors import ProviderError
from planner.geo import decode_polyline, haversine, simplify
from planner.path import RoutePath, Stretch, checkpoint_miles, represented_miles


def straight_road(miles_by_speed):
    """A road running north, one point per mile."""
    total = sum(miles for miles, _ in miles_by_speed)
    coords = [(40 + mile / 69.0, -100.0) for mile in range(total + 1)]
    return RoutePath(coords, [Stretch(miles, miles / mph * 3600) for miles, mph in miles_by_speed])


def test_checkpoints_include_origin_destination_and_every_interval():
    assert checkpoint_miles(120, 50) == [0, 50, 100, 120]


def test_checkpoints_do_not_crowd_the_destination():
    assert checkpoint_miles(101, 50) == [0, 50, 101]


def test_trip_shorter_than_the_interval_still_has_both_ends():
    assert checkpoint_miles(12, 50) == [0, 12]


@pytest.mark.parametrize("interval", [10, 25, 50])
def test_represented_miles_cover_the_route_exactly_once(interval):
    marks = checkpoint_miles(333.3, interval)
    spans = represented_miles(marks)
    assert len(spans) == len(marks)
    assert spans[0][0] == 0 and spans[-1][1] == 333.3
    assert all(a[1] == b[0] for a, b in zip(spans, spans[1:], strict=False))


def test_arrival_time_uses_the_speed_of_each_road():
    route = straight_road([(30, 30), (60, 60)])  # an hour in town, then an hour of highway
    assert route.seconds_at(15) == pytest.approx(1800)
    assert route.seconds_at(30) == pytest.approx(3600)
    assert route.seconds_at(60) == pytest.approx(5400)
    assert route.seconds_at(90) == pytest.approx(7200)


def test_position_follows_the_road():
    route = straight_road([(100, 60)])
    lat, lon = route.position_at(50)
    assert lat == pytest.approx(40 + 50 / 69.0, abs=1e-3)
    assert lon == -100


def test_main_roads_are_the_longest_in_driving_order():
    stretches = [
        Stretch(5, 1, "Main St"),
        Stretch(100, 1, "I 80"),
        Stretch(300, 1, "I 76"),
        Stretch(20, 1, "US 6"),
    ]
    route = RoutePath([(40, -100), (45, -100)], stretches)
    assert route.main_roads() == ["I 80", "I 76"]


def test_decode_polyline_reads_a_real_valhalla_shape():
    # Start of a real response for Denver to Boulder County.
    coords = decode_polyline("cemxjAddbggElBC`BA~LKdWQpAAlFErGEbGEdGEzMKdC?bA@?|F")
    assert coords[0] == pytest.approx((39.73845, -104.99029), abs=1e-4)
    assert all(haversine(a, b) < 0.1 for a, b in zip(coords, coords[1:], strict=False))


def test_simplify_keeps_corners_and_drops_points_on_a_line():
    corner = [(40, -100), (40.5, -100), (41, -100), (41, -99.5), (41, -99)]
    assert simplify(corner, tolerance_mi=0.5) == [0, 2, 4]


def test_an_empty_route_is_a_clear_error():
    with pytest.raises(ProviderError):
        RoutePath([(40, -100)], [])
