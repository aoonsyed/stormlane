from datetime import UTC, datetime

import pytest

from planner.errors import ProviderError
from planner.providers import weather
from planner.providers.weather import HOUR, HourlyForecast, MetNorway, OpenMeteo, SimulatedStorm, snap_to_grid

NOON = int(datetime(2027, 1, 10, 12, tzinfo=UTC).timestamp())


def test_open_meteo_rain_is_moved_to_the_hour_it_falls_in():
    # Open-Meteo's 13:00 value is the rain that fell from 12:00 to 13:00.
    forecast = OpenMeteo._parse(
        {
            "time": [NOON, NOON + HOUR, NOON + 2 * HOUR],
            "wind_speed_10m": [10, 20, 30],
            "wind_gusts_10m": [15, 25, 35],
            "rain": [0, 0.3, 0],
            "showers": [0, 0.1, 0],
            "snowfall": [0, 0, 2.0],
        }
    )
    half_past_noon = forecast.at(NOON + HOUR / 2)
    assert half_past_noon.rain_in_hr == pytest.approx(0.4)
    assert half_past_noon.snow_in_hr == 0
    assert half_past_noon.wind_mph == pytest.approx(15)  # halfway between the hourly winds
    assert forecast.at(NOON + 1.5 * HOUR).snow_in_hr == 2.0


def test_open_meteo_missing_hours_are_an_error_not_calm_weather():
    forecast = OpenMeteo._parse(
        {
            "time": [NOON + i * HOUR for i in range(4)],
            "wind_speed_10m": [10, 10, None, None],
            "wind_gusts_10m": [10, 10, None, None],
            "rain": [0, 0, None, None],
            "showers": [0, 0, None, None],
            "snowfall": [0, 0, None, None],
        }
    )
    assert forecast.at(NOON + 60).wind_mph == 10
    with pytest.raises(ProviderError):
        forecast.at(NOON + 2 * HOUR)


def entry(time, wind, period, amount, symbol):
    data = {"instant": {"details": {"wind_speed": wind}}}
    if period:
        data[period] = {"summary": {"symbol_code": symbol}, "details": {"precipitation_amount": amount}}
    return {"time": time, "data": data}


def test_met_norway_units_snow_and_six_hour_steps():
    forecast = MetNorway._parse(
        [
            entry("2027-01-10T12:00:00Z", 10, "next_1_hours", 2.54, "heavysnow"),
            entry("2027-01-10T13:00:00Z", 10, "next_6_hours", 15.24, "rain"),
            entry("2027-01-10T19:00:00Z", 20, None, 0, ""),
        ]
    )
    first = forecast.at(NOON)
    assert first.wind_mph == pytest.approx(22.37, abs=0.01)
    assert first.snow_in_hr == pytest.approx(1.0)  # 0.1 in of water is about 1 in of snow
    assert first.rain_in_hr == 0
    later = forecast.at(NOON + 4 * HOUR)
    assert later.rain_in_hr == pytest.approx(0.1)  # 0.6 in spread over six hours
    assert later.wind_mph == pytest.approx(33.55, abs=0.01)
    with pytest.raises(ProviderError):
        forecast.at(NOON + 8 * HOUR)


def test_falls_back_to_met_norway(monkeypatch):
    calm = HourlyForecast(NOON, [5, 5], [None, None], [0], [0])

    asked = []

    def refuse(*args):
        asked.append(args)
        raise ProviderError("Daily limit exceeded")

    monkeypatch.setattr(OpenMeteo, "hourly", refuse)
    monkeypatch.setattr(MetNorway, "hourly", lambda self, points, start, end: [calm for _ in points])
    forecasts, source = weather.live_forecast([(40, -100)], NOON, NOON)
    assert source == "MET Norway"
    assert forecasts[0].at(NOON).wind_mph == 5
    weather.live_forecast([(40, -100)], NOON, NOON)
    assert len(asked) == 1  # the second request goes straight to the backup


def test_grid_gets_coarser_only_when_needed():
    points = [(40 + i * 0.05, -100) for i in range(40)]
    assert len(set(snap_to_grid(points, (0.1, 0.5), max_cells=30))) == 21
    assert len(set(snap_to_grid(points, (0.1, 0.5), max_cells=10))) == 5


def test_simulated_storm_peaks_at_its_centre_and_fades():
    storm = SimulatedStorm(lat=41, lon=-95, peak=NOON, radius_mi=60)
    centre, edge = storm.hourly([(41, -95), (41, -90)], NOON, NOON)
    assert centre.at(NOON).wind_mph == pytest.approx(50)
    assert centre.at(NOON).snow_in_hr == pytest.approx(2.4)
    assert edge.at(NOON).wind_mph < 10
