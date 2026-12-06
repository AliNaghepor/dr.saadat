"""Clinic-local timezone contract and DST edge-case tests."""

from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from django.conf import settings
from django.http import HttpResponse
from django.test import RequestFactory
from django.utils import timezone

from dr_saadat.apps.clinic.api.middleware import ClinicTimezoneMiddleware
from dr_saadat.apps.clinic.application.timezone import (
    clinic_localdate,
    clinic_localtime,
    clinic_make_aware,
    clinic_timezone,
)
from dr_saadat.apps.clinic.models import ClinicProfile, Installation


def _configure_clinic_timezone(name: str) -> None:
    installation = Installation.objects.create()
    ClinicProfile.objects.create(installation=installation, name="Test clinic", timezone=name)


@pytest.mark.django_db
def test_clinic_timezone_uses_profile_and_falls_back_to_project_default() -> None:
    assert clinic_timezone().key == settings.TIME_ZONE

    _configure_clinic_timezone("Europe/Berlin")

    assert clinic_timezone().key == "Europe/Berlin"


@pytest.mark.django_db
def test_clinic_local_date_uses_clinic_timezone_not_global_timezone() -> None:
    _configure_clinic_timezone("Europe/Berlin")
    instant = datetime(2026, 12, 5, 22, 30, tzinfo=UTC)

    assert clinic_localdate(instant).isoformat() == "2026-12-05"
    assert clinic_localtime(instant).isoformat() == "2026-12-05T23:30:00+01:00"


@pytest.mark.django_db
def test_clinic_local_date_crosses_utc_midnight_at_clinic_midnight() -> None:
    _configure_clinic_timezone("Europe/Berlin")
    instant = datetime(2026, 12, 5, 23, 30, tzinfo=UTC)

    assert clinic_localdate(instant).isoformat() == "2026-12-06"
    assert clinic_localtime(instant).isoformat() == "2026-12-06T00:30:00+01:00"


@pytest.mark.django_db
def test_request_middleware_activates_clinic_timezone_and_restores_previous_zone() -> None:
    _configure_clinic_timezone("Europe/Berlin")
    request = RequestFactory().get("/api/v1/health/ready/")
    previous_zone = timezone.get_current_timezone_name()
    middleware = ClinicTimezoneMiddleware(
        lambda _request: HttpResponse(timezone.get_current_timezone_name())
    )

    response = middleware(request)

    assert response.content == b"Europe/Berlin"
    assert timezone.get_current_timezone_name() == previous_zone


@pytest.mark.django_db
def test_clinic_make_aware_accepts_unambiguous_local_time() -> None:
    _configure_clinic_timezone("Europe/Berlin")

    result = clinic_make_aware(datetime(2026, 1, 15, 9, 30))

    assert result.isoformat() == "2026-01-15T09:30:00+01:00"


@pytest.mark.django_db
def test_clinic_make_aware_rejects_nonexistent_dst_time() -> None:
    _configure_clinic_timezone("Europe/Berlin")

    with pytest.raises(ValueError, match="does not exist"):
        clinic_make_aware(datetime(2026, 3, 29, 2, 30))


@pytest.mark.django_db
def test_clinic_make_aware_rejects_ambiguous_dst_time() -> None:
    _configure_clinic_timezone("Europe/Berlin")

    with pytest.raises(ValueError, match="ambiguous"):
        clinic_make_aware(datetime(2026, 10, 25, 2, 30))


def test_clinic_make_aware_rejects_already_aware_datetime() -> None:
    with pytest.raises(ValueError, match="naive"):
        clinic_make_aware(datetime(2026, 1, 15, 9, 30, tzinfo=UTC))


@pytest.mark.django_db
def test_workday_uses_clinic_local_date_for_system_business_day() -> None:
    from dr_saadat.apps.workdays.application.commands import get_or_create_workday

    _configure_clinic_timezone("Europe/Berlin")
    instant = datetime(2026, 12, 5, 22, 30, tzinfo=UTC)

    with patch("django.utils.timezone.now", return_value=instant):
        workday = get_or_create_workday()

    assert workday.business_date.isoformat() == "2026-12-05"


def test_liveness_middleware_does_not_query_clinic_profile() -> None:
    request = RequestFactory().get("/api/v1/health/live/")
    middleware = ClinicTimezoneMiddleware(
        lambda _request: HttpResponse(timezone.get_current_timezone_name())
    )

    with patch("dr_saadat.apps.clinic.api.middleware.clinic_timezone") as resolver:
        response = middleware(request)

    resolver.assert_not_called()
    assert response.content == settings.TIME_ZONE.encode()

@pytest.mark.django_db
def test_request_middleware_serializes_drf_datetimes_in_clinic_timezone() -> None:
    from rest_framework.fields import DateTimeField

    _configure_clinic_timezone("Europe/Berlin")
    request = RequestFactory().get("/api/v1/health/ready/")
    instant = datetime(2026, 12, 5, 22, 30, tzinfo=UTC)
    middleware = ClinicTimezoneMiddleware(
        lambda _request: HttpResponse(DateTimeField().to_representation(instant))
    )

    response = middleware(request)

    assert response.content == b"2026-12-05T23:30:00+01:00"
