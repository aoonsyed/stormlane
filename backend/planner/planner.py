"""Puts a trip plan together: routes, then weather at each checkpoint's arrival time, then ranking."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import groupby
from zoneinfo import ZoneInfo

from .alternatives import ROUTE_COUNT, plan_routes
from .corridor import corridor_cells
from .geo import Coord, simplify
from .path import RoutePath, checkpoint_miles, represented_miles
from .providers.geocoding import nearest_city, timezone_at
from .providers.weather import Conditions, SimulatedStorm, live_forecast
from .recommend import explain, rank, score
from .risk import Assessment, Risk, assess


@dataclass(frozen=True)
class Checkpoint:
    mile: float
    point: Coord
    arrival: datetime  # in the local time of the checkpoint
    covers: tuple[float, float]  # the stretch of road, in miles, this checkpoint speaks for


def place_checkpoints(route: RoutePath, departure: datetime, interval_mi: int) -> list[Checkpoint]:
    marks = checkpoint_miles(route.miles, interval_mi)
    checkpoints = []
    for mile, covers in zip(marks, represented_miles(marks), strict=True):
        point = route.position_at(mile)
        arrival = departure + timedelta(seconds=route.seconds_at(mile))
        checkpoints.append(Checkpoint(mile, point, arrival.astimezone(ZoneInfo(timezone_at(point))), covers))
    return checkpoints


def storm_on_route(route: RoutePath, departure: datetime) -> SimulatedStorm:
    """Aim the demo storm at the fastest route, so avoiding it means choosing another one."""
    mile = 0.45 * route.miles
    lat, lon = route.position_at(mile)
    return SimulatedStorm(
        lat=round(lat, 4),
        lon=round(lon, 4),
        peak=int(departure.timestamp() + route.seconds_at(mile)),
        radius_mi=round(min(max(0.14 * route.miles, 18), 110), 1),
    )


def plan_trip(
    origin: Coord,
    destination: Coord,
    departure: datetime,
    load_lb: float,
    interval_mi: int,
    simulate_storm: bool,
) -> dict:
    routes, router = plan_routes(origin, destination, load_lb)
    plans = [place_checkpoints(route, departure, interval_mi) for route in routes]

    # One weather request for every checkpoint of every route.
    everything = [checkpoint for plan in plans for checkpoint in plan]
    start = int(departure.timestamp())
    end = int(max(checkpoint.arrival for checkpoint in everything).timestamp())
    storm = storm_on_route(routes[0], departure) if simulate_storm else None
    points = [checkpoint.point for checkpoint in everything]
    if storm:
        forecasts, source = storm.hourly(points, start, end), storm.name
    else:
        forecasts, source = live_forecast(points, start, end)

    weather = [
        forecast.at(checkpoint.arrival.timestamp())
        for forecast, checkpoint in zip(forecasts, everything, strict=True)
    ]
    remaining = iter(weather)
    route_weather = [[next(remaining) for _ in plan] for plan in plans]
    route_risk = [
        [assess(c.wind_mph, c.rain_in_hr, c.snow_in_hr, load_lb) for c in conditions]
        for conditions in route_weather
    ]
    scores = [
        score(
            [a.level for a in risks],
            [end - start for start, end in (c.covers for c in plan)],
            route.seconds / 3600,
        )
        for route, plan, risks in zip(routes, plans, route_risk, strict=True)
    ]
    order = rank(scores)
    best = order[0]

    return {
        "departure": departure.isoformat(),
        "load_lb": load_lb,
        "interval_mi": interval_mi,
        "recommendation": {
            "route_id": _route_id(best),
            "safe_to_travel": scores[best].passable,
            "reason": explain(scores[best], [scores[i] for i in order[1:]]),
        },
        "routes": [
            _route_json(
                _route_id(i),
                order.index(i) + 1,
                routes[i],
                plans[i],
                route_weather[i],
                route_risk[i],
                scores[i],
            )
            for i in range(len(routes))
        ],
        "corridor": corridor_cells(routes),
        "simulated_storm": storm.__dict__ if storm else None,
        "sources": {"routing": router.name, "weather": source},
        "notices": _notices(routes, router.for_trucks, source),
    }


def _route_id(index: int) -> str:
    return "ABC"[index]


def _notices(routes: list[RoutePath], for_trucks: bool, weather_source: str) -> list[str]:
    notices = []
    if not for_trucks:
        notices.append(
            "Truck specific routing is not available for this trip, so these are general road routes. "
            "Check bridge heights and weight limits before driving."
        )
    if weather_source == "MET Norway":
        notices.append("The main weather service is unavailable, so this forecast comes from MET Norway.")
    if len(routes) < ROUTE_COUNT:
        found = "1 route was" if len(routes) == 1 else f"{len(routes)} different routes were"
        notices.append(f"Only {found} found between these places.")
    return notices


def _route_json(
    route_id: str,
    position: int,
    route: RoutePath,
    checkpoints: list[Checkpoint],
    weather: list[Conditions],
    risks: list[Assessment],
    route_score,
) -> dict:
    roads = route.main_roads()
    kept = simplify(route.coords, tolerance_mi=max(0.02, route.miles / 6000))
    return {
        "id": route_id,
        "rank": position,
        "name": "via " + " and ".join(roads) if roads else f"Route {route_id}",
        "miles": round(route.miles, 1),
        "seconds": round(route.seconds),
        "arrival": checkpoints[-1].arrival.isoformat(),
        "summary": {
            "miles_by_level": {
                level.name: round(miles, 1) for level, miles in route_score.miles_by_level.items()
            },
            "average_risk": round(route_score.average_risk, 2),
            "worst_level": max(risk.level for risk in risks).name,
            "max_wind_mph": round(max(c.wind_mph for c in weather)),
            "max_rain_in_hr": round(max(c.rain_in_hr for c in weather), 2),
            "max_snow_in_hr": round(max(c.snow_in_hr for c in weather), 1),
        },
        # GeoJSON order (lon, lat), with the mile of every vertex so the app can place the truck.
        "geometry": [_lon_lat(route.coords[i]) for i in kept],
        "geometry_miles": [round(route.coord_miles[i], 2) for i in kept],
        "risk_segments": _risk_segments(route, checkpoints, risks),
        "checkpoints": [
            {
                "mile": round(checkpoint.mile, 1),
                "lat": round(checkpoint.point[0], 5),
                "lon": round(checkpoint.point[1], 5),
                "near": nearest_city(checkpoint.point),
                "arrival": checkpoint.arrival.isoformat(),
                "timezone": checkpoint.arrival.tzname(),
                "covers": [round(edge, 2) for edge in checkpoint.covers],
                "level": risk.level.name,
                "drivers": risk.drivers,
                "load_adjusted": risk.load_adjusted,
                "wind_mph": round(conditions.wind_mph, 1),
                "gust_mph": None if conditions.gust_mph is None else round(conditions.gust_mph, 1),
                "rain_in_hr": round(conditions.rain_in_hr, 2),
                "snow_in_hr": round(conditions.snow_in_hr, 2),
            }
            for checkpoint, conditions, risk in zip(checkpoints, weather, risks, strict=True)
        ],
    }


def _risk_segments(route: RoutePath, checkpoints: list[Checkpoint], risks: list[Assessment]) -> list[dict]:
    """The route cut into runs of equal risk, for colouring the line on the map."""
    segments = []
    for level, group in groupby(zip(checkpoints, risks, strict=True), key=lambda pair: pair[1].level):
        run = [checkpoint for checkpoint, _ in group]
        coords = route.slice(run[0].covers[0], run[-1].covers[1])
        kept = simplify(coords, tolerance_mi=max(0.02, route.miles / 6000))
        segments.append({"level": Risk(level).name, "geometry": [_lon_lat(coords[i]) for i in kept]})
    return segments


def _lon_lat(point: Coord) -> list[float]:
    return [round(point[1], 5), round(point[0], 5)]
