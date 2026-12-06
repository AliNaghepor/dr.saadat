"""Activate the configured clinic timezone for each request."""

from __future__ import annotations

from collections.abc import Callable

from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.utils import timezone

from dr_saadat.apps.clinic.application.timezone import clinic_timezone


class ClinicTimezoneMiddleware:
    """Expose clinic-local timezone to Django and DRF date/time serialization."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        # Liveness must remain independent of PostgreSQL availability.
        if request.path == "/api/v1/health/live/":
            with timezone.override(settings.TIME_ZONE):
                return self.get_response(request)

        with timezone.override(clinic_timezone()):
            return self.get_response(request)
