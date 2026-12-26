"""One shared HTTP helper so every service gets the same timeout, headers and error handling."""

import logging
from typing import Any

import requests
from django.conf import settings

from ..errors import ProviderError

logger = logging.getLogger("planner")


class UpstreamError(ProviderError):
    """Raised by `get_json`. Keeps the parsed error body so callers can react to it."""

    def __init__(self, message: str, status: int | None = None, body: Any = None):
        super().__init__(message)
        self.status = status
        self.body = body if isinstance(body, dict) else {}


def get_json(service: str, url: str, params: dict | None = None, timeout: float = 20) -> Any:
    headers = {"User-Agent": settings.HTTP_USER_AGENT, "Accept": "application/json"}
    try:
        response = requests.get(url, params=params, headers=headers, timeout=timeout)
    except requests.RequestException as exc:
        logger.warning("%s request failed: %s", service, type(exc).__name__)
        raise UpstreamError(f"{service} could not be reached. Please try again.") from exc
    try:
        body = response.json()
    except ValueError:
        body = None
    if not response.ok or body is None:
        logger.warning("%s returned HTTP %s", service, response.status_code)
        raise UpstreamError(f"{service} returned an error. Please try again.", response.status_code, body)
    return body
