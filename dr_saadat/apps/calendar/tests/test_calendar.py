import base64
from datetime import date
from typing import Any

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.contrib.auth import get_user_model
from django.db import DatabaseError, transaction
from django.test import override_settings
from rest_framework.test import APIClient

from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.calendar.application.packages import (
    CalendarPackageError,
    canonical_package_bytes,
    install_calendar_package,
)
from dr_saadat.apps.calendar.models import (
    ActiveIranCalendarPackage,
    IranCalendarHoliday,
    IranCalendarPackage,
)
from dr_saadat.apps.core.domain.jalali import (
    format_jalali_date,
    gregorian_to_jalali,
    jalali_to_gregorian,
    parse_jalali_date,
)
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role


def test_jalali_conversion_known_boundaries_and_persian_digits() -> None:
    assert jalali_to_gregorian(1405, 1, 1) == date(2026, 3, 21)
    assert jalali_to_gregorian(1403, 12, 30) == date(2025, 3, 20)
    assert parse_jalali_date("۱۴۰۵/۰۱/۰۱") == date(2026, 3, 21)
    assert parse_jalali_date("١٤٠٥-٠١-٠١") == date(2026, 3, 21)
    assert gregorian_to_jalali(date(2026, 3, 21)) == (1405, 1, 1)
    assert format_jalali_date(date(2026, 3, 21)) == "1405/01/01"
    assert gregorian_to_jalali(date(1821, 3, 21)) == (1200, 1, 1)
    assert gregorian_to_jalali(date(2221, 3, 20)) == (1599, 12, 29)


@pytest.mark.parametrize(
    "value",
    [(1404, 12, 30), (1405, 13, 1), (1405, 1, 32), (1199, 1, 1)],
)
def test_invalid_jalali_dates_are_rejected(value: tuple[int, int, int]) -> None:
    with pytest.raises(ValueError):
        jalali_to_gregorian(*value)


def _signed_package(
    *, private_key: Ed25519PrivateKey, sequence: int = 1
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": 1,
        "release_sequence": sequence,
        "version": f"1405.{sequence}",
        "source": "Test fixture — not an official calendar",
        "source_url": "https://example.test/iran-calendar",
        "valid_from": "2026-03-21",
        "valid_until": "2027-03-20",
        "holidays": [
            {"date": "2026-03-21", "title": "Test holiday", "kind": "national"},
            {"date": "2026-04-01", "title": "Second test holiday", "kind": "other"},
        ],
    }
    signed_payload = {**payload, "signing_key_id": "test-key"}
    signature = private_key.sign(canonical_package_bytes(signed_payload))
    return {
        **payload,
        "signing_key_id": "test-key",
        "signature": base64.b64encode(signature).decode("ascii"),
    }


def _public_key_setting(private_key: Ed25519PrivateKey) -> dict[str, str]:
    public_key = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return {"test-key": base64.b64encode(public_key).decode("ascii")}


@pytest.mark.django_db
def test_signed_calendar_package_is_installed_and_activated_atomically() -> None:
    actor = get_user_model().objects.create_superuser(
        username="calendar-package-admin", password="Strong-test-password-123"
    )
    private_key = Ed25519PrivateKey.generate()
    package_data = _signed_package(private_key=private_key)

    with override_settings(IRAN_CALENDAR_TRUSTED_KEYS=_public_key_setting(private_key)):
        package = install_calendar_package(document=package_data, actor=actor)

    assert package.version == "1405.1"
    assert package.content_sha256
    assert package.holidays.count() == 2
    assert ActiveIranCalendarPackage.objects.get(pk=1).package_id == package.pk


@pytest.mark.django_db
def test_calendar_package_rejects_tampering_and_untrusted_signers() -> None:
    actor = get_user_model().objects.create_superuser(
        username="calendar-package-security-admin", password="Strong-test-password-123"
    )
    private_key = Ed25519PrivateKey.generate()
    package_data = _signed_package(private_key=private_key)
    package_data["holidays"][0]["title"] = "Tampered"

    with override_settings(IRAN_CALENDAR_TRUSTED_KEYS=_public_key_setting(private_key)):
        with pytest.raises(CalendarPackageError, match="signature"):
            install_calendar_package(document=package_data, actor=actor)
    with override_settings(IRAN_CALENDAR_TRUSTED_KEYS={}):
        with pytest.raises(CalendarPackageError, match="not trusted"):
            install_calendar_package(
                document=_signed_package(private_key=private_key), actor=actor
            )


@pytest.mark.django_db
def test_calendar_package_rejects_duplicate_entries_and_invalid_schema() -> None:
    actor = get_user_model().objects.create_superuser(
        username="calendar-package-validation-admin", password="Strong-test-password-123"
    )
    private_key = Ed25519PrivateKey.generate()
    package_data = _signed_package(private_key=private_key)
    package_data["holidays"].append(package_data["holidays"][0])
    with override_settings(IRAN_CALENDAR_TRUSTED_KEYS=_public_key_setting(private_key)):
        with pytest.raises(CalendarPackageError, match="duplicate"):
            install_calendar_package(document=package_data, actor=actor)

    invalid = _signed_package(private_key=private_key)
    invalid["schema_version"] = 2
    with override_settings(IRAN_CALENDAR_TRUSTED_KEYS=_public_key_setting(private_key)):
        with pytest.raises(CalendarPackageError, match="schema"):
            install_calendar_package(document=invalid, actor=actor)


@pytest.mark.django_db
def test_calendar_package_sequence_cannot_be_downgraded_and_records_are_immutable() -> None:
    actor = get_user_model().objects.create_superuser(
        username="calendar-package-immutable-admin", password="Strong-test-password-123"
    )
    private_key = Ed25519PrivateKey.generate()
    with override_settings(IRAN_CALENDAR_TRUSTED_KEYS=_public_key_setting(private_key)):
        package = install_calendar_package(
            document=_signed_package(private_key=private_key, sequence=2), actor=actor
        )
        with pytest.raises(CalendarPackageError, match="newer"):
            install_calendar_package(
                document=_signed_package(private_key=private_key, sequence=1), actor=actor
            )

    with pytest.raises(DatabaseError):
        with transaction.atomic():
            IranCalendarPackage.objects.filter(pk=package.pk).update(version="tampered")
    holiday = IranCalendarHoliday.objects.get(package=package)
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            IranCalendarHoliday.objects.filter(pk=holiday.pk).update(title="tampered")


@pytest.mark.django_db
def test_signed_package_install_api_and_holiday_read_api() -> None:
    admin = get_user_model().objects.create_superuser(
        username="calendar-api-admin", password="Strong-test-password-123"
    )
    private_key = Ed25519PrivateKey.generate()
    client = APIClient()
    client.force_authenticate(user=admin)

    with override_settings(IRAN_CALENDAR_TRUSTED_KEYS=_public_key_setting(private_key)):
        installed = client.post(
            "/api/v1/calendar/admin/packages/",
            _signed_package(private_key=private_key),
            format="json",
        )
        assert installed.status_code == 201
        newer = client.post(
            "/api/v1/calendar/admin/packages/",
            _signed_package(private_key=private_key, sequence=2),
            format="json",
        )
        holidays = client.get("/api/v1/calendar/holidays/?year=1405")
        historical = client.get(
            "/api/v1/calendar/holidays/?year=1405&version=1405.1"
        )

    assert newer.status_code == 201
    assert holidays.status_code == 200
    assert holidays.data["package"]["version"] == "1405.2"
    assert len(holidays.data["results"]) == 2
    assert holidays.data["results"][0]["jalali_date"] == "1405/01/01"
    assert historical.status_code == 200
    assert historical.data["package"]["version"] == "1405.1"
    assert AuditEvent.objects.filter(
        action="calendar.package.installed", object_id=str(installed.data["id"])
    ).exists()


@pytest.mark.django_db
def test_calendar_conversion_and_holiday_api_require_permissions() -> None:
    user = get_user_model().objects.create_user(
        username="calendar-reader", password="Strong-test-password-123"
    )
    profile = IdentityProfile.objects.create(user=user)
    client = APIClient()
    client.force_authenticate(user=user)
    assert client.get(
        "/api/v1/calendar/convert/?date=1405%2F01%2F01&calendar=jalali"
    ).status_code == 403
    permission = PermissionCode.objects.get(code="calendar.read")
    role = Role.objects.create(code="calendar_reader", name="Calendar reader")
    role.permissions.add(permission)
    profile.roles.add(role)
    user = get_user_model().objects.get(pk=user.pk)
    client = APIClient()
    client.force_authenticate(user=user)
    assert client.post("/api/v1/calendar/admin/packages/", {}, format="json").status_code == 403

    converted = client.get(
        "/api/v1/calendar/convert/?date=۱۴۰۵%2F۰۱%2F۰۱&calendar=jalali"
    )
    assert converted.status_code == 200
    assert converted.data["gregorian"] == "2026-03-21"
    assert converted.data["jalali"] == "1405/01/01"
    assert client.get("/api/v1/calendar/holidays/?year=1405").status_code == 404
