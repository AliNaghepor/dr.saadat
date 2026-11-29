"""HTTP middleware for safe request ID propagation."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID, uuid4

from django.http import HttpRequest, HttpResponseBase

from dr_saadat.apps.core.api.request_context import (
    reset_current_request_id,
    set_current_request_id,
)

REQUEST_ID_HEADER = "X-Request-ID"

GetResponse = Callable[[HttpRequest], HttpResponseBase]


def _resolve_request_id(value: str | None) -> str:
    """Accept only canonical UUIDv4 values; replace all other input."""

    if value:
        try:
            parsed = UUID(value)
        except ValueError:
            pass
        else:
            if parsed.version == 4 and str(parsed) == value.lower():
                return str(parsed)

    return str(uuid4())


class RequestIDMiddleware:
    """Attach a validated request ID to the request, response, and log context."""

    def __init__(self, get_response: GetResponse) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        request_id = _resolve_request_id(request.headers.get(REQUEST_ID_HEADER))
        setattr(request, "request_id", request_id)  # noqa: B010
        token = set_current_request_id(request_id)

        try:
            response = self.get_response(request)
        finally:
            reset_current_request_id(token)

        response.headers[REQUEST_ID_HEADER] = request_id
        return response
