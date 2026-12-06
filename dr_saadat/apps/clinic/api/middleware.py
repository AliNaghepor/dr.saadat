"""Activate the configured clinic timezone for each request."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from django.http import HttpRequest, HttpResponse
from django.utils import timezone

from dr_saadat.apps.clinic.application.timezone import clinic_timezone


class ClinicTimezoneMiddleware:
    """Expose clinic-local timezone to Django and DRF date/time serialization."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        with timezone.override(clinic_timezone()):
            response: Any = self.get_response(request)
        return response
