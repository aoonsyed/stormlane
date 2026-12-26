"""Request validation. Messages are shown to the driver as they are."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone
from rest_framework import serializers

from .corridor import MAX_CELLS
from .geo import haversine
from .providers.geocoding import timezone_at
from .providers.weather import SimulatedStorm, latest_supported_time

INTERVALS_MI = (10, 25, 50)
MAX_LOAD_LB = 80_000


class PointSerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=-85, max_value=85)
    lon = serializers.FloatField(min_value=-180, max_value=180)

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        return value["lat"], value["lon"]


class LoadField(serializers.FloatField):
    def __init__(self, **kwargs):
        super().__init__(
            min_value=0,
            max_value=MAX_LOAD_LB,
            error_messages={
                "required": "Enter the load weight.",
                "invalid": "Enter the load weight as a number.",
                "min_value": "Load weight cannot be negative.",
                "max_value": f"Load weight must be {MAX_LOAD_LB:,} lb or less.",
            },
            **kwargs,
        )


class PlanSerializer(serializers.Serializer):
    origin = PointSerializer(error_messages={"required": "Choose where the trip starts."})
    destination = PointSerializer(error_messages={"required": "Choose where the trip ends."})
    departure_local = serializers.CharField(error_messages={"required": "Choose a departure date and time."})
    load_lb = LoadField()
    interval_mi = serializers.ChoiceField(choices=INTERVALS_MI, default=25)
    simulate_storm = serializers.BooleanField(default=False)

    def validate_departure_local(self, value: str) -> datetime:
        try:
            departure = datetime.fromisoformat(value)
        except ValueError:
            raise serializers.ValidationError("Enter a valid departure date and time.") from None
        if departure.tzinfo:
            raise serializers.ValidationError(
                "Send the departure as local time at the origin, without an offset."
            )
        return departure

    def validate(self, data):
        if haversine(data["origin"], data["destination"]) < 1:
            raise serializers.ValidationError(
                {"destination": "The destination is the same place as the origin."}
            )

        # A driver means the clock on the wall where the trip starts.
        departure = data.pop("departure_local").replace(tzinfo=ZoneInfo(timezone_at(data["origin"])))
        now = timezone.now()
        if departure < now - timedelta(hours=1):
            raise serializers.ValidationError({"departure_local": "Departure is in the past."})
        # Leave room for the trip itself and the 48 hour heatmap inside the forecast.
        latest = latest_supported_time(now) - timedelta(hours=72)
        if departure > latest:
            message = f"Weather forecasts only reach departures up to {latest:%B} {latest.day}."
            raise serializers.ValidationError({"departure_local": message})
        data["departure"] = departure
        return data


class StormSerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=-85, max_value=85)
    lon = serializers.FloatField(min_value=-180, max_value=180)
    peak = serializers.IntegerField(min_value=0)
    radius_mi = serializers.FloatField(min_value=1, max_value=500)

    def to_internal_value(self, data):
        return SimulatedStorm(**super().to_internal_value(data))


class CorridorSerializer(serializers.Serializer):
    cells = serializers.ListField(
        child=serializers.ListField(
            child=serializers.FloatField(min_value=-180, max_value=180), min_length=2, max_length=2
        ),
        min_length=1,
        max_length=max(MAX_CELLS, 400),
    )
    departure = serializers.DateTimeField()
    load_lb = LoadField()
    simulated_storm = StormSerializer(required=False, allow_null=True, default=None)

    def validate_cells(self, value):
        return [(lat, lon) for lat, lon in value]
