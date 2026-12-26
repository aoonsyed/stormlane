"""Weather services, all normalised to the same hourly shape.

* Open-Meteo (primary): one request covers many places, 16 days ahead, rain and snow separated.
* MET Norway (fallback): one place per request. Used when Open-Meteo is down or its free daily
  limit is used up, which happens on shared cloud servers.
* SimulatedStorm: a made up storm for demonstrating the app on a calm day. Always labelled.
"""

import logging
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import exp, floor
from typing import Protocol

from django.conf import settings
from django.core.cache import cache

from ..errors import ProviderError
from ..geo import Coord, haversine, offset
from .http import get_json

logger = logging.getLogger("planner")

HOUR = 3600
CACHE_SECONDS = 30 * 60
MM_PER_INCH = 25.4
MPH_PER_MS = 2.23694


@dataclass(frozen=True)
class Conditions:
    wind_mph: float
    gust_mph: float | None
    rain_in_hr: float
    snow_in_hr: float


@dataclass(frozen=True)
class HourlyForecast:
    """Hourly weather at one place.

    Wind and gusts are values AT each hour. Rain and snow are totals for the hour that STARTS
    there, which is what a truck passing through during that hour experiences.
    """

    start: int  # Unix time of the first entry, on the hour
    wind: list[float]
    gust: list[float | None]
    rain: list[float]
    snow: list[float]

    def at(self, timestamp: float) -> Conditions:
        position = (timestamp - self.start) / HOUR
        i = floor(position)
        if i < 0 or i >= len(self.rain):
            raise ProviderError(
                "The forecast does not reach the end of this trip. Choose an earlier departure."
            )
        fraction = position - i
        j = min(i + 1, len(self.wind) - 1)

        def blend(values: Sequence[float | None]) -> float | None:
            a, b = values[i], values[j]
            return None if a is None or b is None else a + fraction * (b - a)

        return Conditions(blend(self.wind), blend(self.gust), self.rain[i], self.snow[i])


class WeatherSource(Protocol):
    name: str

    def hourly(self, points: Sequence[Coord], start: int, end: int) -> list[HourlyForecast]:
        """Forecasts covering the hours from `start` to `end` for each point, in order."""


def snap_to_grid(points: Iterable[Coord], sizes: Sequence[float], max_cells: int) -> list[Coord]:
    """Round points to the finest grid that needs at most `max_cells` separate forecasts.

    Weather models have cells several miles wide, so neighbouring checkpoints share a forecast.
    """
    points = list(points)
    snapped: list[Coord] = []
    for size in sizes:
        snapped = [
            (round(round(lat / size) * size, 4), round(round(lon / size) * size, 4)) for lat, lon in points
        ]
        if len(set(snapped)) <= max_cells:
            break
    return snapped


def fetch_with_cache(
    prefix: str, points: Sequence[Coord], fetch: Callable[[list[Coord]], list[HourlyForecast]]
) -> list[HourlyForecast]:
    """Look each point up in the cache and fetch only the missing ones."""
    keys = {point: f"weather:{prefix}:{point[0]}:{point[1]}" for point in points}
    found = cache.get_many(keys.values())
    missing = [point for point, key in keys.items() if key not in found]
    if missing:
        fetched = {keys[point]: forecast for point, forecast in zip(missing, fetch(missing), strict=True)}
        cache.set_many(fetched, CACHE_SECONDS)
        found.update(fetched)
    return [found[keys[point]] for point in points]


class OpenMeteo:
    name = "Open-Meteo"
    batch_size = 100

    def hourly(self, points: Sequence[Coord], start: int, end: int) -> list[HourlyForecast]:
        # Rain and snow are reported for the hour that just ENDED, so one more hour is needed.
        first_day = datetime.fromtimestamp(start, UTC).date()
        last_day = datetime.fromtimestamp(end + 2 * HOUR, UTC).date()

        def fetch(missing: list[Coord]) -> list[HourlyForecast]:
            batches = [missing[i : i + self.batch_size] for i in range(0, len(missing), self.batch_size)]
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = pool.map(lambda batch: self._fetch(batch, first_day, last_day), batches)
                return [forecast for batch in results for forecast in batch]

        cells = snap_to_grid(points, (0.1, 0.2, 0.3, 0.5), max_cells=300)
        return fetch_with_cache(f"om:{first_day}:{last_day}", cells, fetch)

    def _fetch(self, points: list[Coord], first_day, last_day) -> list[HourlyForecast]:
        params = {
            "latitude": ",".join(str(lat) for lat, _ in points),
            "longitude": ",".join(str(lon) for _, lon in points),
            "hourly": "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall",
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "timeformat": "unixtime",
            "timezone": "GMT",
            "start_date": first_day.isoformat(),
            "end_date": last_day.isoformat(),
        }
        if settings.OPEN_METEO_API_KEY:
            params["apikey"] = settings.OPEN_METEO_API_KEY
        body = get_json("The weather service", f"{settings.OPEN_METEO_URL}/v1/forecast", params)
        places = body if isinstance(body, list) else [body]
        if len(places) != len(points) or any("hourly" not in place for place in places):
            raise ProviderError("The weather service sent an incomplete forecast. Please try again.")
        return [self._parse(place["hourly"]) for place in places]

    @staticmethod
    def _parse(hourly: dict) -> HourlyForecast:
        wind = hourly["wind_speed_10m"]
        rain = [
            None if a is None or b is None else a + b
            for a, b in zip(hourly["rain"], hourly["showers"], strict=True)
        ]
        snow = hourly["snowfall"]
        # Move rain and snow from "the past hour" to "the hour starting now".
        rain, snow = rain[1:], snow[1:]
        # The far end of a forecast can be empty. Stop there rather than treat it as calm.
        usable = next(
            (i for i, values in enumerate(zip(wind, rain, snow, strict=False)) if None in values), len(rain)
        )
        return HourlyForecast(
            hourly["time"][0],
            wind[: usable + 1],
            hourly["wind_gusts_10m"][: usable + 1],
            rain[:usable],
            snow[:usable],
        )


class MetNorway:
    name = "MET Norway"
    requests_per_second = 18  # their terms allow 20

    def __init__(self):
        self._lock = threading.Lock()
        self._next_slot = 0.0

    def hourly(self, points: Sequence[Coord], start: int, end: int) -> list[HourlyForecast]:
        def fetch(missing: list[Coord]) -> list[HourlyForecast]:
            with ThreadPoolExecutor(max_workers=12) as pool:
                return list(pool.map(self._fetch, missing))

        cells = snap_to_grid(points, (0.25, 0.5, 0.75), max_cells=160)
        return fetch_with_cache("met", cells, fetch)

    def _wait_for_slot(self) -> None:
        with self._lock:
            slot = max(self._next_slot, time.monotonic())
            self._next_slot = slot + 1 / self.requests_per_second
        time.sleep(max(0.0, slot - time.monotonic()))

    def _fetch(self, point: Coord) -> HourlyForecast:
        self._wait_for_slot()
        url = f"{settings.MET_NORWAY_URL}/weatherapi/locationforecast/2.0/complete"
        body = get_json("The backup weather service", url, {"lat": point[0], "lon": point[1]})
        return self._parse(body["properties"]["timeseries"])

    @staticmethod
    def _parse(series: list[dict]) -> HourlyForecast:
        """Entries are hourly for about two and a half days, then every six hours."""
        times = [int(datetime.fromisoformat(entry["time"]).timestamp()) for entry in series]
        wind: list[float] = []
        gust: list[float | None] = []
        rain: list[float] = []
        snow: list[float] = []
        for i, entry in enumerate(series):
            now = entry["data"]["instant"]["details"]
            later = series[i + 1]["data"]["instant"]["details"] if i + 1 < len(series) else now
            wind_now, wind_later = now["wind_speed"] * MPH_PER_MS, later["wind_speed"] * MPH_PER_MS
            gust_now = now.get("wind_speed_of_gust")
            hours = (times[i + 1] - times[i]) // HOUR if i + 1 < len(series) else 0

            period, period_hours = entry["data"].get("next_1_hours"), 1
            if period is None or hours > 1:
                period, period_hours = entry["data"].get("next_6_hours"), 6
            if not hours or period is None:
                wind.append(wind_now)
                gust.append(None)
                break
            liquid = period["details"].get("precipitation_amount", 0.0) / period_hours / MM_PER_INCH
            symbol = period["summary"]["symbol_code"]
            frozen = 1.0 if "snow" in symbol else 0.5 if "sleet" in symbol else 0.0
            for hour in range(hours):
                wind.append(wind_now + (wind_later - wind_now) * hour / hours)
                gust.append(None if gust_now is None else gust_now * MPH_PER_MS)
                rain.append(liquid * (1 - frozen))
                snow.append(liquid * frozen * 10)  # an inch of water is about ten inches of snow
        return HourlyForecast(times[0], wind, gust, rain, snow)


@dataclass(frozen=True)
class SimulatedStorm:
    """A storm crossing the trip from the west. Snow in the north, rain further south."""

    lat: float
    lon: float
    peak: int  # Unix time when the storm is centred on (lat, lon)
    radius_mi: float

    name = "Simulated storm"
    speed_mph = 18
    snow_line = 37.0

    def hourly(self, points: Sequence[Coord], start: int, end: int) -> list[HourlyForecast]:
        first = start - start % HOUR
        hours = [first + i * HOUR for i in range((end - first) // HOUR + 3)]
        return [self._forecast(point, hours) for point in points]

    def _forecast(self, point: Coord, hours: list[int]) -> HourlyForecast:
        wind, rain, snow = [], [], []
        for hour in hours:
            centre = offset((self.lat, self.lon), 0, self.speed_mph * (hour - self.peak) / HOUR)
            distance = haversine(point, centre) / self.radius_mi
            wind.append(9 + 41 * exp(-(distance**2) / 1.4))
            fall = exp(-(distance**2) / 0.8)
            is_snow = point[0] >= self.snow_line
            snow.append(2.4 * fall if is_snow else 0.0)
            rain.append(0.0 if is_snow else 0.8 * fall)
        return HourlyForecast(hours[0], wind, [value * 1.35 for value in wind], rain, snow)


_met_norway = MetNorway()


MAIN_SOURCE_DOWN = "weather:main-source-down"
RETRY_MAIN_SOURCE_AFTER = 5 * 60


def live_forecast(points: Sequence[Coord], start: int, end: int) -> tuple[list[HourlyForecast], str]:
    """Real weather and the name of the service it came from."""
    if not cache.get(MAIN_SOURCE_DOWN):
        try:
            return OpenMeteo().hourly(points, start, end), OpenMeteo.name
        except ProviderError as exc:
            logger.warning("Open-Meteo failed, using MET Norway instead: %s", exc.message)
            # A used up daily limit does not come back in seconds, so do not ask on every request.
            cache.set(MAIN_SOURCE_DOWN, True, RETRY_MAIN_SOURCE_AFTER)
    return _met_norway.hourly(points, start, end), MetNorway.name


def latest_supported_time(now: datetime) -> datetime:
    """Open-Meteo forecasts today and the next 15 days; stay a little inside that."""
    return now + timedelta(days=14, hours=12)
