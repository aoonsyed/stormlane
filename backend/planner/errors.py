"""Errors that are safe to show to the driver, and their HTTP form."""

from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler


class PlannerError(Exception):
    """A problem with a message written for the person using the app."""

    status_code = 422

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class ProviderError(PlannerError):
    """A third party service failed or refused the request."""

    status_code = 502


def _first_message(detail) -> str:
    if isinstance(detail, dict):
        return _first_message(next(iter(detail.values())))
    if isinstance(detail, list):
        return _first_message(next((item for item in detail if item), "Invalid request."))
    return str(detail)


def exception_handler(exc, context):
    """Return every handled error as {"error": message, "fields": {...}?}."""
    if isinstance(exc, PlannerError):
        return Response({"error": exc.message}, status=exc.status_code)
    response = drf_exception_handler(exc, context)
    if response is None:
        return None
    if isinstance(exc, ValidationError):
        response.data = {"error": _first_message(exc.detail), "fields": exc.detail}
    else:
        response.data = {"error": _first_message(response.data)}
    return response
