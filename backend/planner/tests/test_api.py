from datetime import datetime, timedelta

import pytest
from rest_framework.test import APIClient

from planner.geo import haversine
from planner.providers.routing import road_name

CHICAGO = {"lat": 41.8781, "lon": -87.6298}
DENVER = {"lat": 39.7392, "lon": -104.9903}
LOS_ANGELES = {"lat": 34.05, "lon": -118.24}
NEW_YORK = {"lat": 40.71, "lon": -74.0}


@pytest.fixture
def client():
    return APIClient()


def body(**changes):
    tomorrow = (datetime.now() + timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0)
    return {
        "origin": CHICAGO,
        "destination": DENVER,
        "departure_local": tomorrow.isoformat(),
        "load_lb": 42_000,
        "interval_mi": 50,
        **changes,
    }


def plan(client, **changes):
    response = client.post("/api/plan", body(**changes), format="json")
    assert response.status_code == 200, response.data
    return response.data


def test_plan_returns_three_different_ranked_routes(client, fake_services):
    data = plan(client)
    routes = data["routes"]
    assert [route["id"] for route in routes] == ["A", "B", "C"]
    assert sorted(route["rank"] for route in routes) == [1, 2, 3]
    assert len({route["name"] for route in routes}) == 3
    best = next(route for route in routes if route["rank"] == 1)
    assert data["recommendation"]["route_id"] == best["id"]
    assert data["sources"]["routing"] == "Valhalla truck routing"


@pytest.mark.parametrize("interval", [10, 25, 50])
def test_checkpoints_are_spaced_by_the_chosen_interval(client, fake_services, interval):
    for route in plan(client, interval_mi=interval)["routes"]:
        miles = [checkpoint["mile"] for checkpoint in route["checkpoints"]]
        assert miles[0] == 0 and miles[-1] == route["miles"]
        assert all(b - a == pytest.approx(interval) for a, b in zip(miles[:-2], miles[1:-1], strict=True))


def test_checkpoint_arrivals_advance_from_departure_to_arrival(client, fake_services):
    data = plan(client)
    departure = datetime.fromisoformat(data["departure"])
    assert departure.utcoffset() in (timedelta(hours=-6), timedelta(hours=-5))  # Chicago time
    for route in data["routes"]:
        times = [datetime.fromisoformat(checkpoint["arrival"]) for checkpoint in route["checkpoints"]]
        assert times[0] == departure
        assert times == sorted(times)
        assert (times[-1] - departure).total_seconds() == pytest.approx(route["seconds"], abs=1)
        assert times[-1].utcoffset() == times[0].utcoffset() - timedelta(hours=1)  # Denver is an hour behind


def test_miles_per_level_add_up_to_the_route(client, fake_services):
    for route in plan(client)["routes"]:
        assert sum(route["summary"]["miles_by_level"].values()) == pytest.approx(route["miles"], abs=0.3)


def test_risk_segments_join_up_along_the_whole_route(client, fake_services):
    for route in plan(client, simulate_storm=True)["routes"]:
        segments = route["risk_segments"]
        assert segments[0]["geometry"][0] == route["geometry"][0]
        assert segments[-1]["geometry"][-1] == route["geometry"][-1]
        for a, b in zip(segments, segments[1:], strict=False):
            assert a["geometry"][-1] == b["geometry"][0]
            assert a["level"] != b["level"]


def test_simulated_storm_moves_the_recommendation_off_the_fastest_route(client, fake_services):
    data = plan(client, simulate_storm=True)
    assert data["sources"]["weather"] == "Simulated storm"
    assert data["recommendation"]["route_id"] != "A"
    assert data["routes"][0]["summary"]["worst_level"] == "NO_TRAVEL"
    assert not any(url.endswith("/v1/forecast") for url in fake_services)


def test_all_checkpoints_share_one_weather_request(client, fake_services):
    plan(client)
    assert sum(url.endswith("/v1/forecast") for url in fake_services) == 1


def test_coast_to_coast_uses_the_general_router_and_says_so(client, fake_services):
    data = plan(client, origin=LOS_ANGELES, destination=NEW_YORK)
    assert data["sources"]["routing"] == "OSRM road routing"
    assert "general road routes" in data["notices"][0]


def test_corridor_returns_49_hours_for_every_cell(client, fake_services):
    data = plan(client)
    request = {"cells": data["corridor"]["cells"], "departure": data["departure"], "load_lb": 42_000}
    response = client.post("/api/corridor", request, format="json")
    assert response.status_code == 200, response.data
    for layer in ("wind", "rain", "snow", "risk"):
        values = response.data["values"][layer]
        assert len(values) == len(request["cells"])
        assert {len(series) for series in values} == {49}


def test_corridor_covers_every_checkpoint(client, fake_services):
    data = plan(client)
    cells, spacing = data["corridor"]["cells"], data["corridor"]["spacing_mi"]
    for route in data["routes"]:
        for checkpoint in route["checkpoints"]:
            here = (checkpoint["lat"], checkpoint["lon"])
            assert min(haversine(here, cell) for cell in cells) <= spacing


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"destination": CHICAGO}, "The destination is the same place as the origin."),
        ({"departure_local": "2020-01-01T08:00"}, "Departure is in the past."),
        ({"departure_local": "soon"}, "Enter a valid departure date and time."),
        ({"load_lb": -5}, "Load weight cannot be negative."),
        ({"load_lb": 90_000}, "Load weight must be 80,000 lb or less."),
        ({"load_lb": "heavy"}, "Enter the load weight as a number."),
        ({"interval_mi": 30}, '"30" is not a valid choice.'),
    ],
)
def test_bad_input_gets_a_clear_message(client, changes, message):
    response = client.post("/api/plan", body(**changes), format="json")
    assert response.status_code == 400
    assert response.data["error"] == message


def test_departure_beyond_the_forecast_is_refused(client):
    later = (datetime.now() + timedelta(days=30)).isoformat()
    response = client.post("/api/plan", body(departure_local=later), format="json")
    assert response.status_code == 400
    assert response.data["error"].startswith("Weather forecasts only reach departures up to")


def test_city_suggestions_put_the_largest_match_first(client):
    places = client.get("/api/places", {"q": "den"}).data["places"]
    assert places[0]["label"] == "Denver, CO"
    assert places[0]["timezone"] == "America/Denver"


def test_city_suggestions_accept_a_state(client):
    places = client.get("/api/places", {"q": "Springfield, IL"}).data["places"]
    assert [place["label"] for place in places] == ["Springfield, IL"]


def test_road_names_prefer_interstates_and_drop_direction():
    assert road_name(["Lincoln Highway", "US 30", "I 80 West"]) == "I 80"
    assert road_name(["Bannock Street"]) == "Bannock Street"
    assert road_name([]) == ""


def test_service_check_reports_each_service(client, monkeypatch):
    from planner.errors import ProviderError
    from planner.providers.routing import Osrm, Valhalla
    from planner.providers.weather import MetNorway, OpenMeteo

    def refuse(*args, **kwargs):
        raise ProviderError("Daily limit exceeded")

    for source, method in (
        (Valhalla, "alternatives"),
        (Osrm, "alternatives"),
        (OpenMeteo, "hourly"),
        (MetNorway, "hourly"),
    ):
        monkeypatch.setattr(source, method, refuse)
    monkeypatch.setattr("planner.diagnostics.search_addresses", lambda query: [])
    data = client.get("/api/health/services").data
    assert data["app_can_plan_trips"] is False
    assert data["services"]["weather"]["problem"] == "Daily limit exceeded"
    assert data["services"]["address_search"]["ok"] is True
