import pytest

from planner.risk import Risk, assess

LIGHT = 20_000


@pytest.mark.parametrize(
    ("wind", "expected"),
    [
        (0, Risk.LOW), (24.9, Risk.LOW), (25, Risk.MODERATE), (34, Risk.MODERATE), (34.9, Risk.MODERATE),
        (35, Risk.HIGH), (44, Risk.HIGH), (45, Risk.SEVERE), (54.9, Risk.SEVERE), (55, Risk.NO_TRAVEL),
        (90, Risk.NO_TRAVEL),
    ],
)  # fmt: skip
def test_wind_thresholds(wind, expected):
    assert assess(wind, 0, 0, LIGHT).level == expected


@pytest.mark.parametrize(
    ("rain", "expected"),
    [
        (0, Risk.LOW), (0.099, Risk.LOW), (0.10, Risk.MODERATE), (0.249, Risk.MODERATE), (0.25, Risk.HIGH),
        (0.50, Risk.SEVERE), (1.00, Risk.SEVERE), (1.01, Risk.NO_TRAVEL),
    ],
)  # fmt: skip
def test_rain_thresholds(rain, expected):
    assert assess(0, rain, 0, LIGHT).level == expected


@pytest.mark.parametrize(
    ("snow", "expected"),
    [
        (0.49, Risk.LOW), (0.5, Risk.MODERATE), (1.0, Risk.HIGH), (2.0, Risk.SEVERE), (3.0, Risk.SEVERE),
        (3.01, Risk.NO_TRAVEL),
    ],
)  # fmt: skip
def test_snow_thresholds(snow, expected):
    assert assess(0, 0, snow, LIGHT).level == expected


@pytest.mark.parametrize(
    ("wind", "load", "expected", "adjusted"),
    [
        (55, 0, Risk.NO_TRAVEL, False),
        (50, 30_000, Risk.SEVERE, False),  # exactly 30,000 lb is not "more than"
        (50, 30_001, Risk.NO_TRAVEL, True),
        (40, 40_000, Risk.HIGH, False),
        (40, 40_001, Risk.SEVERE, True),
        (30, 80_000, Risk.MODERATE, False),  # load rules start at 35 mph
    ],
)
def test_load_rules(wind, load, expected, adjusted):
    result = assess(wind, 0, 0, load)
    assert (result.level, result.load_adjusted) == (expected, adjusted)


def test_the_worst_condition_sets_the_level_and_is_named():
    result = assess(wind_mph=30, rain_in_hr=0.6, snow_in_hr=0, load_lb=LIGHT)
    assert result.level == Risk.SEVERE
    assert result.drivers == ["rain"]


def test_all_conditions_at_the_worst_level_are_named():
    assert assess(26, 0.12, 0, LIGHT).drivers == ["wind", "rain"]


def test_low_risk_names_no_drivers():
    assert assess(5, 0, 0, LIGHT).drivers == []


def test_load_rule_is_not_credited_when_other_weather_is_worse():
    result = assess(wind_mph=40, rain_in_hr=1.5, snow_in_hr=0, load_lb=45_000)
    assert result.level == Risk.NO_TRAVEL
    assert result.load_adjusted is False


def test_heatmap_index_always_agrees_with_the_level():
    for load in (10_000, 35_000, 45_000):
        for wind in range(0, 70):
            for rain in (0, 0.1, 0.24999, 0.5, 1.0, 1.2):
                for snow in (0, 0.7, 2.0, 3.0, 4.0):
                    result = assess(wind + 0.5, rain, snow, load)
                    assert int(result.index) == result.level
