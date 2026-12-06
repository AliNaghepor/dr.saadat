"""Clinic-local timezone contract and DST edge-case tests."""

from datetime import UTC, date, datetime
from unittest.mock import PropertyMock, patch

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.fields import DateField, DateTimeField

from dr_saadat.apps.clinic.api.middleware import ClinicTimezoneMiddleware
from dr_saadat.apps.clinic.application.timezone import (
    clinic_localdate,
    clinic_localtime,
    clinic_make_aware,
    clinic_timezone,
)
from dr_saadat.apps.clinic.models import ClinicProfile, Installation
from dr_saadat.apps.finance.models import PatientInstallment
from dr_saadat.apps.insurance.models import (
    InsuranceContract,
    InsuranceReferral,
    Insurer,
    TariffVersion,
)
from dr_saadat.apps.treatments.models import PatientToothStatus, TreatmentSession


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
    _configure_clinic_timezone("Europe/Berlin")
    request = RequestFactory().get("/api/v1/health/ready/")
    instant = datetime(2026, 12, 5, 22, 30, tzinfo=UTC)
    middleware = ClinicTimezoneMiddleware(
        lambda _request: HttpResponse(DateTimeField().to_representation(instant))
    )

    response = middleware(request)

    assert response.content == b"2026-12-05T23:30:00+01:00"



@pytest.mark.django_db
def test_business_date_defaults_and_statuses_follow_clinic_timezone() -> None:
    _configure_clinic_timezone("America/Los_Angeles")
    instant = datetime(2026, 12, 6, 2, 0, tzinfo=UTC)
    clinic_date = date(2026, 12, 5)

    with patch("django.utils.timezone.now", return_value=instant):
        assert TreatmentSession._meta.get_field("session_date").get_default() == clinic_date
        assert PatientToothStatus._meta.get_field("recorded_on").get_default() == clinic_date

        actor = get_user_model().objects.create_user(
            username="clinic-timezone-insurance-test",
            password="Strong-test-password-123",
        )
        insurer = Insurer.objects.create(
            code="CLINIC-TZ-INS",
            name="Clinic timezone test insurer",
            created_by=actor,
            updated_by=actor,
        )
        contract = InsuranceContract(
            insurer=insurer,
            status=InsuranceContract.Status.ACTIVE,
            valid_from=clinic_date,
            valid_to=clinic_date,
        )
        assert contract.is_valid_on()

        tariff_version = TariffVersion(valid_from=clinic_date, valid_to=clinic_date)
        assert tariff_version.is_valid_on()

        installment = PatientInstallment(due_date=clinic_date)
        with (
            patch.object(
                PatientInstallment,
                "remaining_amount_rial",
                new_callable=PropertyMock,
                return_value=100,
            ),
            patch.object(
                PatientInstallment,
                "paid_amount_rial",
                new_callable=PropertyMock,
                return_value=0,
            ),
        ):
            assert installment.status == "unpaid"


@pytest.mark.django_db
def test_referral_age_alert_uses_clinic_local_creation_and_current_dates() -> None:
    _configure_clinic_timezone("America/Los_Angeles")
    created_at = datetime(2026, 11, 16, 1, 0, tzinfo=UTC)
    current_instant = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
    referral = InsuranceReferral(created_at=created_at)

    with patch("django.utils.timezone.now", return_value=current_instant):
        assert referral.alerts() == ["created_20_days"]


@pytest.mark.django_db
def test_clinic_timezone_changes_datetime_but_never_shifts_date_only_values() -> None:
    _configure_clinic_timezone("America/Los_Angeles")
    request = RequestFactory().get("/api/v1/health/ready/")
    instant = datetime(2026, 12, 6, 2, 0, tzinfo=UTC)
    business_date = date(2026, 12, 5)
    middleware = ClinicTimezoneMiddleware(
        lambda _request: HttpResponse(
            f"{DateTimeField().to_representation(instant)}|"
            f"{DateField().to_representation(business_date)}"
        )
    )

    response = middleware(request)

    assert response.content == b"2026-12-05T18:00:00-08:00|2026-12-05"
