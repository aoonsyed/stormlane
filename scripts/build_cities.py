"""Build backend/planner/data/cities.json from the GeoNames extract in `geonamescache`.

Run once when the data needs refreshing:  pip install geonamescache && python scripts/build_cities.py
The app only needs the small file this produces, not the 180 MB package.
GeoNames data is licensed CC BY 4.0 (https://www.geonames.org).
"""

import json
from pathlib import Path

import geonamescache

OUTPUT = Path(__file__).resolve().parent.parent / "backend/planner/data/cities.json"
CANADA = {
    "01": "AB", "02": "BC", "03": "MB", "04": "NB", "05": "NL", "07": "NS",
    "08": "ON", "09": "PE", "10": "QC", "11": "SK", "12": "YT", "13": "NT", "14": "NU",
}  # fmt: skip

rows = []
for city in geonamescache.GeonamesCache().get_cities().values():
    country, admin = city["countrycode"], city["admin1code"]
    if country == "US":
        region = admin
    elif country == "CA":
        region = CANADA.get(admin, "")
    else:
        continue
    rows.append(
        [
            city["name"],
            region,
            country,
            round(city["latitude"], 4),
            round(city["longitude"], 4),
            city["population"],
        ]
    )

rows.sort(key=lambda row: -row[5])
OUTPUT.write_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":")))
print(f"{len(rows)} cities written to {OUTPUT}")
