"""Checks every outside service from wherever the app runs. Open /api/health/services after deploying."""

import time
from collections.abc import Callable

from .errors import PlannerError
from .providers.geocoding import search_addresses
from .providers.routing import Osrm, Valhalla
from .providers.weather import HOUR, MetNorway, OpenMeteo

CHICAGO, MILWAUKEE = (41.88, -87.63), (43.04, -87.91)


def check_services() -> dict:
    now = int(time.time())
    checks: dict[str, Callable[[], object]] = {
        "truck_routing": lambda: Valhalla(40_000).alternatives(CHICAGO, MILWAUKEE)[0].miles,
        "backup_routing": lambda: Osrm().alternatives(CHICAGO, MILWAUKEE)[0].miles,
        "weather": lambda: OpenMeteo().hourly([CHICAGO], now, now + 48 * HOUR)[0].at(now),
        "backup_weather": lambda: MetNorway().hourly([CHICAGO], now, now + 48 * HOUR)[0].at(now),
        "address_search": lambda: search_addresses("233 S Wacker Dr, Chicago"),
    }
    results = {}
    for name, check in checks.items():
        started = time.monotonic()
        try:
            check()
            results[name] = {"ok": True}
        except PlannerError as exc:
            results[name] = {"ok": False, "problem": exc.message}
        except (KeyError, ValueError, TypeError, IndexError) as exc:
            results[name] = {"ok": False, "problem": f"Unexpected answer: {type(exc).__name__}"}
        results[name]["seconds"] = round(time.monotonic() - started, 2)

    routing = results["truck_routing"]["ok"] or results["backup_routing"]["ok"]
    weather = results["weather"]["ok"] or results["backup_weather"]["ok"]
    return {"app_can_plan_trips": routing and weather, "services": results}
