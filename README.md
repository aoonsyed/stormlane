# Stormlane

Weather aware truck routing. Enter a trip, a departure time and a load weight. Stormlane finds three
truck routes, checks the weather at the time the truck will reach each checkpoint, and recommends
the safest route.

**Live app:** <https://stormlane-black.vercel.app>

**Stack:** React, TypeScript, MapLibre · Django, Django REST Framework

## What it does

* Three different routes from a truck routing engine that knows the vehicle's weight and size
* A weather checkpoint every 10, 25 or 50 miles, using the forecast for the truck's arrival time there
* Risk levels from the brief's wind, rain, snow and load rules
* A recommendation that says why the route won
* A weather heatmap along the trip corridor with a smooth 0 to 48 hour slider
* "Simulate a storm", clearly labelled, to see the rules at work on a calm day

## Run it

Needs Python 3.12+ and Node 22+. No API keys and no database.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cd backend && python manage.py runserver          # http://127.0.0.1:8000

cd frontend && npm install && npm run dev         # in a second terminal, http://localhost:5173
```

Tests: `pytest` in the root folder, `npm test` in `frontend`.

To work offline, run `python scripts/fake_services.py` and point the service URLs in
`backend/config/settings.py` at it with environment variables.

## Deploy

See [DEPLOY.md](DEPLOY.md). `vercel.json` builds the React app
as static files and runs Django as a Python function under `/api`. Optional settings are in `.env.example`.
After deploying, `/api/health/services` shows whether every outside service answers.

## How a plan is made

1. **Routes** (`alternatives.py`). Ask Valhalla for a truck route and two alternatives. Drop near copies
   that share over 80% of the road. If fewer than three remain, route through major highway junctions to
   either side, and reject detours that double back.
2. **Checkpoints** (`path.py`). Place them along the road and work out each arrival time from the speed
   of every road on the way, not from one average speed.
3. **Weather** (`providers/weather.py`). Fetch all checkpoints of all routes in as few requests as possible.
4. **Risk** (`risk.py`). Classify each checkpoint. The worst single condition decides.
5. **Ranking** (`recommend.py`). Fewest Severe miles, then fewest High miles, then lowest average risk,
   then shortest time.

The heatmap loads in a second request, so routes appear without waiting for it.

## Decisions worth knowing

| Question the brief leaves open | Choice |
| --- | --- |
| Where does No Travel rank? | Before Severe. If every route has No Travel weather, the app says not to drive. |
| Ranges that share an edge (rain 0.25) | The value belongs to the higher level. |
| Gaps between ranges (wind 34.6 mph) | The next level starts at its own lower limit, so 34.6 is still Moderate. |
| Wind speed or gusts? | Sustained wind decides the level. Gusts are shown for information. |
| Which miles belong to a checkpoint? | Halfway to the next checkpoint on both sides, so levels add up to the full distance. |
| Average risk | Mean level from 0 (Low) to 4 (No Travel), weighted by miles. |
| Whose clock? | Departure is local time at the origin. Each arrival is local time at that checkpoint. |
| Slider hour 0 | The departure time. The truck marker shows where the driver will be at each hour. |

**Rain timing.** Open-Meteo reports the rain of the *past* hour. A truck arriving at 2:20 needs the value
stamped 3:00, so the series is shifted by an hour. Wind is a moment in time and is interpolated instead.

**Heatmap.** MapLibre's built in heatmap shows how many points are close together, not a value such as wind
speed. Stormlane draws its own picture: the geometry is worked out once, and moving the slider only blends
numbers and looks up colours. Slider position lives outside React state, so playback does not re-render the page.

## Services

| Purpose | Main | If it fails or cannot help |
| --- | --- | --- |
| Routing | Valhalla, truck profile | OSRM, for trips over about 920 miles in a straight line. Not truck specific, and the app says so. |
| Weather | Open-Meteo | MET Norway |
| Places | Bundled GeoNames city list | Nominatim, for street addresses |
| Map | OpenFreeMap | |

## Limits

* Arrival times are driving time only. Rest breaks and hours of service are not included.
* The routing and backup services are free public servers with no uptime promise. Each address can be
  changed with an environment variable to use a hosted or self run one.
* MET Norway gives snow as melted water. Snow depth is estimated at ten times that amount.
* Covers the United States and Canada for city search, and addresses in Mexico too.

## API

| Request | Returns |
| --- | --- |
| `GET /api/places?q=denv` | City suggestions. Add `address=1` to search street addresses. |
| `POST /api/plan` | Routes, checkpoints, risk and the recommendation |
| `POST /api/corridor` | 49 hourly values of wind, rain, snow and risk for each heatmap cell |

Data: © OpenStreetMap contributors, Open-Meteo (CC BY 4.0), MET Norway (CC BY 4.0), GeoNames (CC BY 4.0).
