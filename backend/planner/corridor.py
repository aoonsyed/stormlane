"""The weather field around the routes that feeds the heatmap."""

from collections.abc import Sequence
from datetime import datetime
from math import ceil, cos, floor, radians

from .geo import MILES_PER_DEGREE, Coord, ProximityIndex
from .path import RoutePath
from .providers.weather import HOUR, SimulatedStorm, live_forecast
from .risk import THRESHOLDS, assess

FORECAST_HOURS = 48
MAX_CELLS = 170
CELL_SIZES_DEG = (0.12, 0.18, 0.25, 0.35, 0.5, 0.65, 0.8, 1.0, 1.3, 1.7, 2.2)


def corridor_cells(routes: Sequence[RoutePath]) -> dict:
    """An even grid of points covering a band around every route.

    Uses the finest spacing that stays under MAX_CELLS, so short trips get more detail and a
    coast to coast trip does not need thousands of forecasts.
    """
    for size in CELL_SIZES_DEG:
        reach = max(18.0, 1.1 * size * MILES_PER_DEGREE)
        points = [point for route in routes for point in route.sample(max(2.0, reach / 4))]
        index = ProximityIndex(points, reach)
        lats = [lat for lat, _ in points]
        lons = [lon for _, lon in points]
        lon_size = size / cos(radians((min(lats) + max(lats)) / 2))
        cells: list[Coord] = [
            (round(row * size, 4), round(col * lon_size, 4))
            for row in range(floor(min(lats) / size) - 2, ceil(max(lats) / size) + 3)
            for col in range(floor(min(lons) / lon_size) - 2, ceil(max(lons) / lon_size) + 3)
            if index.near((row * size, col * lon_size))
        ]
        if len(cells) <= MAX_CELLS:
            break
    return {
        "cells": cells,
        "spacing_mi": round(size * MILES_PER_DEGREE, 1),
        "reach_mi": round(reach, 1),
    }


def corridor_forecast(
    cells: Sequence[Coord], departure: datetime, load_lb: float, storm: SimulatedStorm | None
) -> dict:
    """Hour 0 (departure) to 48 for every cell: wind, rain, snow and the combined risk index."""
    start = int(departure.timestamp())
    end = start + FORECAST_HOURS * HOUR
    if storm:
        forecasts, source = storm.hourly(cells, start, end), storm.name
    else:
        forecasts, source = live_forecast(cells, start, end)

    result: dict[str, list[list[float]]] = {"wind": [], "rain": [], "snow": [], "risk": []}
    for forecast in forecasts:
        series = [forecast.at(start + hour * HOUR) for hour in range(FORECAST_HOURS + 1)]
        result["wind"].append([round(c.wind_mph, 1) for c in series])
        result["rain"].append([round(c.rain_in_hr, 3) for c in series])
        result["snow"].append([round(c.snow_in_hr, 2) for c in series])
        result["risk"].append(
            [round(assess(c.wind_mph, c.rain_in_hr, c.snow_in_hr, load_lb).index, 2) for c in series]
        )
    return {"start": departure.isoformat(), "source": source, "thresholds": THRESHOLDS, "values": result}
