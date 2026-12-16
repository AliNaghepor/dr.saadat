"""Activate the configured clinic timezone for each request."""

from __future__ import annotations

from collections.abc import Callable

from django.conf import settings
from django.db import OperationalError
from django.http import HttpRequest, HttpResponse
from django.urls import Resolver404, resolve
from django.utils import timezone

from dr_saadat.apps.clinic.application.timezone import clinic_timezone


class ClinicTimezoneMiddleware:
    """Expose clinic-local timezone to Django and DRF date/time serialization."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        # Operational probes and public schema/docs do not need clinic business time.
        request_path = request.path_info
        if not request_path.startswith("/api/v1/") or request_path in {
            "/api/v1/health/live/",
            "/api/v1/metrics/",
        }:
            with timezone.override(settings.TIME_ZONE):
                return self.get_response(request)

        try:
            resolve(request.path_info)
        except Resolver404:
            with timezone.override(settings.TIME_ZONE):
                return self.get_response(request)

        try:
            clinic_zone = clinic_timezone()
        except OperationalError:
            # Keep health/readiness handling and its standard error envelope in control
            # when PostgreSQL is unavailable; timezone activation is best-effort then.
            clinic_zone = timezone.get_default_timezone()

        with timezone.override(clinic_zone):
            return self.get_response(request)
