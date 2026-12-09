"""Low-cardinality HTTP response metrics middleware."""

from __future__ import annotations

from collections.abc import Callable

from django.http import HttpRequest, HttpResponseBase

from dr_saadat.apps.core.api.metrics import record_request

GetResponse = Callable[[HttpRequest], HttpResponseBase]


class RequestMetricsMiddleware:
    """Count response status by bounded HTTP method; never retain URL or request data."""

    def __init__(self, get_response: GetResponse) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        method = request.method or ""
        try:
            response = self.get_response(request)
        except Exception:
            record_request(method, 500)
            raise
        record_request(method, response.status_code)
        return response
