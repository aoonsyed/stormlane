"""Offline stand in for Valhalla, OSRM, Open-Meteo and Nominatim, for development and tests.

    python scripts/fake_services.py            # listens on http://127.0.0.1:9000

Then start Django with VALHALLA_URL, OSRM_URL, OPEN_METEO_URL, MET_NORWAY_URL and NOMINATIM_URL
all set to that address. Response shapes were copied from the real services. Roads are straight
lines between cities on a rough interstate network, so this is not for real trip planning.
"""

import heapq
import json
import math
import os
import random
import sys
from datetime import UTC, date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
from planner.alternatives import JUNCTIONS  # noqa: E402
from planner.geo import haversine  # noqa: E402

EXTRA = {
    "Davenport": (41.52, -90.58), "North Platte": (41.12, -100.77), "Champaign": (40.12, -88.24),
    "Springfield IL": (39.78, -89.65), "Limon": (39.26, -103.69), "Peoria": (40.69, -89.59),
    "St. Joseph": (39.77, -94.85), "Colby": (39.40, -101.05), "Grand Island": (40.92, -98.34),
}  # fmt: skip
CITIES = JUNCTIONS | EXTRA
ROADS = """
I 80:Chicago,Davenport,Des Moines,Omaha,North Platte,Cheyenne,Salt Lake City,Reno,Sacramento
I 80:Chicago,Toledo,Cleveland,Pittsburgh,Harrisburg
I 76:North Platte,Denver
I 25:Cheyenne,Denver,Albuquerque,El Paso
I 55:Chicago,Springfield IL,St. Louis,Memphis,Jackson,New Orleans
I 57:Chicago,Champaign,St. Louis
I 74:Davenport,Peoria,Champaign,Indianapolis,Cincinnati
I 70:Denver,Limon,Salina,Kansas City,St. Louis,Indianapolis,Columbus,Pittsburgh
I 35:Minneapolis,Des Moines,Kansas City,Wichita,Oklahoma City,Dallas,San Antonio
I 40:Flagstaff,Albuquerque,Amarillo,Oklahoma City,Little Rock,Memphis,Nashville,Knoxville
I 65:Chicago,Indianapolis,Louisville,Nashville,Birmingham,Mobile
I 44:St. Louis,Springfield,Oklahoma City
I 29:Kansas City,Omaha,Sioux Falls,Fargo
I 72:Champaign,Springfield IL,St. Joseph
US 36:St. Joseph,Colby,Limon
"""


def network():
    graph = {}
    for line in ROADS.strip().splitlines():
        road, names = line.split(":")
        names = names.split(",")
        for a, b in zip(names, names[1:], strict=False):
            graph.setdefault(a, []).append((b, road))
            graph.setdefault(b, []).append((a, road))
    return graph


GRAPH = network()


def shortest(a, b, penalty=None):
    """City names and roads of the quickest way from a to b on the rough network."""
    queue, seen = [(0.0, a, [a], [])], set()
    while queue:
        cost, city, cities, roads = heapq.heappop(queue)
        if city == b:
            return cities, roads
        if city in seen:
            continue
        seen.add(city)
        for other, road in GRAPH[city]:
            factor = 1.35 if penalty and frozenset((city, other)) in penalty else 1.0
            step = haversine(CITIES[city], CITIES[other]) * factor
            heapq.heappush(queue, (cost + step, other, cities + [other], roads + [road]))
    raise ValueError("no path")


def wiggle(a, b):
    """Points along a gently curved line, so the shape looks like a road."""
    miles = haversine(a, b)
    rng = random.Random(f"{sorted([a, b])}")
    waves = [(rng.uniform(-1, 1) * 0.012, k) for k in range(1, 7)]
    count = max(2, int(miles / 1.5))
    dy, dx = b[0] - a[0], b[1] - a[1]
    points = []
    forward = a < b
    for i in range(count + 1):
        t = i / count
        u = t if forward else 1 - t
        bend = sum(size * math.sin(math.pi * k * u) for size, k in waves) * (1 if forward else -1)
        points.append((a[0] + dy * t - dx * bend, a[1] + dx * t + dy * bend))
    return points


def encode(points):
    out, last_lat, last_lon = [], 0, 0
    for lat, lon in points:
        lat, lon = round(lat * 1e6), round(lon * 1e6)
        for delta in (lat - last_lat, lon - last_lon):
            value = ~(delta << 1) if delta < 0 else delta << 1
            while value >= 0x20:
                out.append(chr((0x20 | (value & 0x1F)) + 63))
                value >>= 5
            out.append(chr(value + 63))
        last_lat, last_lon = lat, lon
    return "".join(out)


def nearest(point):
    return min(GRAPH, key=lambda name: haversine(point, CITIES[name]))


def legs(points, penalty=None):
    """List of (road, miles, seconds, coords) for a drive through `points`."""
    result, used = [], set()
    for start, end in zip(points, points[1:], strict=False):
        cities, roads = shortest(nearest(start), nearest(end), penalty)
        stops = [start, *(CITIES[city] for city in cities), end]
        for a, b, road in zip(stops, stops[1:], ["", *roads, ""], strict=False):
            if haversine(a, b) < 0.05:
                continue
            miles = haversine(a, b) * 1.06
            result.append((road, miles, miles / (62 if road else 30) * 3600, wiggle(a, b)))
        used |= {frozenset(pair) for pair in zip(cities, cities[1:], strict=False)}
    return result, used


def merge(parts):
    coords, spans = [], []
    for road, miles, seconds, shape in parts:
        begin = max(0, len(coords) - 1)
        coords += shape if not coords else shape[1:]
        spans.append((road, miles, seconds, begin, len(coords) - 1))
    return coords, spans


def valhalla(query):
    request = json.loads(query["json"][0])
    points = [(place["lat"], place["lon"]) for place in request["locations"]]
    if sum(haversine(a, b) for a, b in zip(points, points[1:], strict=False)) > 932:
        return 400, {"error_code": 154, "error": "Path distance exceeds the max distance limit"}

    def trip(parts):
        coords, spans = merge(parts)
        steps = [
            {
                "street_names": [f"{road} West"] if road else [], "length": miles, "time": seconds,
                "begin_shape_index": begin, "end_shape_index": end,
            }
            for road, miles, seconds, begin, end in spans
        ]  # fmt: skip
        return {"legs": [{"maneuvers": steps, "shape": encode(coords)}], "status": 0, "units": "miles"}

    parts, used = legs(points)
    body = {"trip": trip(parts)}
    if request.get("alternates"):
        body["alternates"] = [{"trip": trip(legs(points, used)[0])}]
    return 200, body


def osrm(path, query):
    pairs = [pair.split(",") for pair in path.rsplit("/", 1)[1].split(";")]
    parts, _ = legs([(float(lat), float(lon)) for lon, lat in pairs])
    coords, spans = merge(parts)
    steps = [
        {"distance": miles * 1609.344, "duration": seconds, "ref": road, "name": ""}
        for road, miles, seconds, _, _ in spans
    ]
    return 200, {"code": "Ok", "routes": [{"legs": [{"steps": steps}], "geometry": encode(coords)}]}


def open_meteo(query):
    lats = [float(value) for value in query["latitude"][0].split(",")]
    lons = [float(value) for value in query["longitude"][0].split(",")]
    first = date.fromisoformat(query["start_date"][0])
    last = date.fromisoformat(query["end_date"][0])
    start = datetime.combine(first, datetime.min.time(), UTC)
    hours = ((last - first).days + 1) * 24
    times = [int((start + timedelta(hours=i)).timestamp()) for i in range(hours)]

    def place(lat, lon):
        def value(time, scale):
            hour = time / 3600
            return scale * max(0, math.sin(lon / 3 - hour / 9) * math.cos(lat / 1.6 + hour / 20))

        wet = [value(time, 0.32) for time in times]
        cold = lat > 40.5
        return {
            "latitude": lat, "longitude": lon,
            "hourly": {
                "time": times,
                "wind_speed_10m": [8 + value(time + 7200, 30) for time in times],
                "wind_gusts_10m": [12 + value(time + 7200, 42) for time in times],
                "rain": [0.0 if cold else rate for rate in wet],
                "showers": [0.0] * hours,
                "snowfall": [rate * 4 if cold else 0.0 for rate in wet],
            },
        }  # fmt: skip

    places = [place(lat, lon) for lat, lon in zip(lats, lons, strict=True)]
    return 200, places if len(places) > 1 else places[0]


def nominatim(query):
    return 200, [
        {
            "display_name": f"{query['q'][0]}, Denver, Colorado, United States",
            "lat": "39.7527",
            "lon": "-104.9992",
        }
    ]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        url = urlsplit(self.path)  # not urlparse, which cuts the path at ";"
        query = parse_qs(url.query)
        if url.path == "/route":
            status, body = valhalla(query)
        elif url.path.startswith("/route/v1/"):
            status, body = osrm(url.path, query)
        elif url.path == "/v1/forecast":
            status, body = open_meteo(query)
        elif url.path == "/search":
            status, body = nominatim(query)
        else:
            status, body = 404, {"error": "not found"}
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 9000), Handler).serve_forever()
