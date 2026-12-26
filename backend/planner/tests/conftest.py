import sys
from pathlib import Path

import pytest
from django.core.cache import cache

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()


@pytest.fixture
def fake_services(monkeypatch):
    """Answer every outgoing request from scripts/fake_services.py, without a network."""
    import fake_services as fake

    from planner.providers import http, routing, weather

    calls = []

    def get_json(service, url, params=None, timeout=20):
        calls.append(url)
        query = {key: [str(value)] for key, value in (params or {}).items()}
        if url.endswith("/v1/forecast"):
            status, body = fake.open_meteo(query)
        elif "/route/v1/" in url:
            status, body = fake.osrm(url, query)
        else:
            status, body = fake.valhalla(query)
        if status != 200:
            raise http.UpstreamError("refused", status, body)
        return body

    monkeypatch.setattr(routing, "get_json", get_json)
    monkeypatch.setattr(weather, "get_json", get_json)
    return calls
