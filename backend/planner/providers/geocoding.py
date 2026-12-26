"""Place search.

City names are matched against a bundled list, so suggestions appear instantly while typing and
never hit a rate limit. Street addresses go to Nominatim, whose terms do not allow
search-as-you-type, so that only happens when the driver asks for it.
"""

import json
import unicodedata
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from tzfpy import get_tz

from ..geo import Coord, ProximityIndex, haversine
from .http import get_json

CITIES_FILE = Path(__file__).resolve().parent.parent / "data" / "cities.json"
NEAREST_CITY_MI = 35


@dataclass(frozen=True)
class Place:
    label: str
    lat: float
    lon: float
    timezone: str


def timezone_at(point: Coord) -> str:
    return get_tz(point[1], point[0]) or "UTC"


def _normalise(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return " ".join(text.replace(",", " ").replace(".", " ").split())


@lru_cache(maxsize=1)
def _cities() -> list[tuple[str, str, float, float]]:
    """(search text, label, lat, lon), largest city first."""
    rows = json.loads(CITIES_FILE.read_text(encoding="utf-8"))
    return [
        (_normalise(f"{name} {region}"), f"{name}, {region}" if region else name, lat, lon)
        for name, region, _country, lat, lon, _population in rows
    ]


def suggest_cities(query: str, limit: int = 6) -> list[dict]:
    wanted = _normalise(query)
    if not wanted:
        return []
    matches = [city for city in _cities() if city[0].startswith(wanted)][:limit]
    if len(matches) < limit:
        matches += [city for city in _cities() if f" {wanted}" in city[0]][: limit - len(matches)]
    return [asdict(Place(label, lat, lon, timezone_at((lat, lon)))) for _, label, lat, lon in matches]


def search_addresses(query: str, limit: int = 5) -> list[dict]:
    key = f"geocode:{_normalise(query)}".replace(" ", "_")
    cached = cache.get(key)
    if cached is not None:
        return cached
    params = {
        "q": query,
        "format": "jsonv2",
        "limit": limit,
        "accept-language": "en",
        "countrycodes": "us,ca,mx",
    }
    places = [
        asdict(
            Place(
                label=item["display_name"],
                lat=float(item["lat"]),
                lon=float(item["lon"]),
                timezone=timezone_at((float(item["lat"]), float(item["lon"]))),
            )
        )
        for item in get_json("The address search", f"{settings.NOMINATIM_URL}/search", params, timeout=10)
    ]
    cache.set(key, places, 24 * 3600)
    return places


@lru_cache(maxsize=1)
def _city_index() -> ProximityIndex:
    return ProximityIndex([(lat, lon) for _, _, lat, lon in _cities()], NEAREST_CITY_MI)


@lru_cache(maxsize=1)
def _labels() -> dict[Coord, str]:
    return {(lat, lon): label for _, label, lat, lon in _cities()}


def nearest_city(point: Coord) -> str | None:
    """The closest listed city, so checkpoints read "near Peoria, IL" instead of coordinates."""
    nearby = _city_index().within(point)
    return _labels()[min(nearby, key=lambda city: haversine(point, city))] if nearby else None
