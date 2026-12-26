from django.core.cache import cache
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .corridor import corridor_forecast
from .diagnostics import check_services
from .planner import plan_trip
from .providers.geocoding import search_addresses, suggest_cities
from .serializers import CorridorSerializer, PlanSerializer


@api_view(["GET"])
def places(request):
    """City suggestions while typing, or a full address search with `address=1`."""
    query = request.query_params.get("q", "").strip()[:200]
    if len(query) < 2:
        return Response({"places": []})
    wants_address = request.query_params.get("address") == "1"
    return Response({"places": search_addresses(query) if wants_address else suggest_cities(query)})


@api_view(["POST"])
def plan(request):
    """Three routes with checkpoints, risk and a recommendation."""
    serializer = PlanSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    return Response(plan_trip(**serializer.validated_data))


@api_view(["POST"])
def corridor(request):
    """Hourly weather for the heatmap. Separate from `plan` so routes show up without waiting for it."""
    serializer = CorridorSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    return Response(
        corridor_forecast(data["cells"], data["departure"], data["load_lb"], data["simulated_storm"])
    )


@api_view(["GET"])
def health(request):
    return Response({"status": "ok"})


@api_view(["GET"])
def health_services(request):
    """Live status of the outside services, remembered for a minute so it cannot be used to flood them."""
    return Response(cache.get_or_set("health:services", check_services, 60))
