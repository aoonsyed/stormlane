from planner.recommend import explain, rank, score
from planner.risk import Risk


def make(hours, **miles):
    levels = [Risk[name.upper()] for name in miles]
    return score(levels, list(miles.values()), hours)


def test_severe_miles_come_first_even_if_everything_else_is_worse():
    short_severe = make(5, low=290, severe=10)
    long_high = make(9, high=400)
    assert rank([short_severe, long_high]) == [1, 0]


def test_high_miles_break_a_tie_on_severe():
    assert rank([make(5, low=100, high=50), make(9, moderate=150, high=0)]) == [1, 0]


def test_average_risk_breaks_a_tie_on_severe_and_high():
    assert rank([make(5, moderate=100, low=50), make(6, moderate=50, low=100)]) == [1, 0]


def test_shortest_time_wins_when_the_weather_is_equal():
    assert rank([make(8, low=300), make(5, low=280), make(6, low=290)]) == [1, 2, 0]


def test_no_travel_is_worse_than_any_amount_of_severe():
    assert rank([make(5, low=100, no_travel=5), make(9, severe=500)]) == [1, 0]


def test_tiny_rounding_differences_do_not_outrank_travel_time():
    assert rank([make(9, low=300, high=20.01), make(5, low=300, high=20.04)]) == [1, 0]


def test_average_risk_is_weighted_by_miles():
    assert make(1, low=90, no_travel=10).average_risk == 0.4


def test_explanation_names_the_rule_that_decided():
    best, other = make(6, low=300, severe=5), make(5, low=250, severe=60)
    assert explain(best, [other]) == (
        "It has the fewest miles in Severe weather (5 mi, next best 60 mi). "
        "It takes 1 h longer than the fastest route."
    )


def test_explanation_warns_when_no_route_is_safe():
    text = explain(make(5, low=100, no_travel=20), [make(6, no_travel=40)])
    assert "Do not drive" in text


def test_explanation_for_equal_weather():
    assert explain(make(5, low=100), [make(6, low=100)]) == (
        "Weather risk is the same on the best routes, so the shorter drive wins."
    )
