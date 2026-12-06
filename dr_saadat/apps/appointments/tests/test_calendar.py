"""Regression tests for Jalali conversion and signed calendar package imports."""

import base64
import hashlib
import io
import json
import zipfile
from datetime import date, time, timedelta
from typing import Any
from unittest.mock import patch

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from persiantools.jdatetime import JalaliDate
from rest_framework.test import APIClient

from dr_saadat.apps.appointments.models import (
    CalendarDay,
    CalendarPackage,
    DoctorScheduleException,
    DoctorWeeklySchedule,
)
from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.workforce.models import Doctor

User = get_user_model()


def _signed_package(
    *, year: int, version: str, private_key: Ed25519PrivateKey, corrupt_signature: bool = False
) -> bytes:
    first = JalaliDate(year, 1, 1).to_gregorian()
    end = JalaliDate(year + 1, 1, 1).to_gregorian()
    days: list[dict[str, Any]] = []
    for offset in range((end - first).days):
        gregorian = first + timedelta(days=offset)
        jalali = JalaliDate.to_jalali(gregorian)
        event = (
            [
                {
                    "title": "New year",
                    "category": "national",
                    "is_official_holiday": True,
                }
            ]
            if offset == 0
            else []
        )
        days.append(
            {
                "date": gregorian.isoformat(),
                "jalali_date": f"{jalali.year:04d}-{jalali.month:02d}-{jalali.day:02d}",
                "is_official_holiday": bool(event),
                "events": event,
            }
        )
    days_bytes = json.dumps(days, ensure_ascii=False, separators=(",", ":")).encode()
    manifest = {
        "schema_version": 1,
        "calendar_year": year,
        "package_version": version,
        "source": "tehran_university_calendar_center",
        "source_url": "https://calendar.ut.ac.ir/documents/calendar.pdf",
        "published_at": "2026-03-01T10:00:00+03:30",
        "day_count": len(days),
        "event_count": 1,
        "days_sha256": hashlib.sha256(days_bytes).hexdigest(),
        "key_id": "test-key",
    }
    manifest_bytes = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    signature = private_key.sign(manifest_bytes)
    if corrupt_signature:
        signature = bytes([signature[0] ^ 1]) + signature[1:]
    archive_bytes = io.BytesIO()
    with zipfile.ZipFile(archive_bytes, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", manifest_bytes)
        archive.writestr("days.json", days_bytes)
        archive.writestr("manifest.sig", base64.b64encode(signature))
    return archive_bytes.getvalue()


def _client() -> tuple[APIClient, Any]:
    user = User.objects.create_superuser(
        username="calendar-admin", password="Strong-test-password-123"
    )
    client = APIClient()
    client.force_authenticate(user=user)
    return client, user


def _upload(content: bytes) -> SimpleUploadedFile:
    return SimpleUploadedFile("calendar.zip", content, content_type="application/zip")


@pytest.mark.django_db
def test_jalali_conversion_accepts_persian_digits_and_rejects_invalid_leap_day() -> None:
    client, _ = _client()
    converted = client.get("/api/v1/appointments/calendar/convert/?jalali_date=۱۴۰۳-۱۲-۳۰")
    assert converted.status_code == 200
    assert converted.data == {
        "jalali_date": "1403-12-30",
        "gregorian_date": "2025-03-20",
    }

    reverse = client.get("/api/v1/appointments/calendar/convert/?gregorian_date=2025-03-20")
    assert reverse.status_code == 200
    assert reverse.data["jalali_date"] == "1403-12-30"

    invalid = client.get("/api/v1/appointments/calendar/convert/?jalali_date=1402-12-30")
    assert invalid.status_code == 400


@pytest.mark.django_db
def test_signed_calendar_package_imports_all_days_and_serves_month() -> None:
    client, user = _client()
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    encoded_public_key = base64.b64encode(public_key).decode()
    with override_settings(APPOINTMENT_CALENDAR_PUBLIC_KEYS={"test-key": encoded_public_key}):
        with patch(
            "dr_saadat.apps.appointments.application.calendar_packages.lock_calendar_year"
        ) as calendar_lock:
            imported = client.post(
                "/api/v1/appointments/calendar/packages/",
                {
                    "package_file": _upload(
                        _signed_package(year=1405, version="1.0.0", private_key=private_key)
                    )
                },
                format="multipart",
            )
            calendar_lock.assert_called_once_with(1405)
        assert imported.status_code == 201
        package = CalendarPackage.objects.get(pk=imported.data["id"])
        assert package.imported_by == user
        assert package.is_active
        assert CalendarDay.objects.filter(calendar_package=package).count() == package.day_count
        assert AuditEvent.objects.filter(
            action="appointments.calendar.package_imported", object_id=str(package.pk)
        ).exists()

        month = client.get("/api/v1/appointments/calendar/month/?year=1405&month=1")
        assert month.status_code == 200
        assert month.data["package"]["package_version"] == "1.0.0"
        assert len(month.data["days"]) == 31
        assert month.data["days"][0]["is_official_holiday"] is True


@pytest.mark.django_db
def test_invalid_signature_does_not_install_or_activate_calendar_package() -> None:
    client, _ = _client()
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    with override_settings(
        APPOINTMENT_CALENDAR_PUBLIC_KEYS={"test-key": base64.b64encode(public_key).decode()}
    ):
        response = client.post(
            "/api/v1/appointments/calendar/packages/",
            {
                "package_file": _upload(
                    _signed_package(
                        year=1405,
                        version="1.0.0",
                        private_key=private_key,
                        corrupt_signature=True,
                    )
                )
            },
            format="multipart",
        )
    assert response.status_code == 400
    assert CalendarPackage.objects.count() == 0
    assert CalendarDay.objects.count() == 0


@pytest.mark.django_db
def test_failed_new_calendar_version_keeps_previous_active_package() -> None:
    client, _ = _client()
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    with override_settings(
        APPOINTMENT_CALENDAR_PUBLIC_KEYS={"test-key": base64.b64encode(public_key).decode()}
    ):
        first = client.post(
            "/api/v1/appointments/calendar/packages/",
            {
                "package_file": _upload(
                    _signed_package(year=1405, version="1.0.0", private_key=private_key)
                )
            },
            format="multipart",
        )
        assert first.status_code == 201
        failed_upgrade = client.post(
            "/api/v1/appointments/calendar/packages/",
            {
                "package_file": _upload(
                    _signed_package(
                        year=1405,
                        version="2.0.0",
                        private_key=private_key,
                        corrupt_signature=True,
                    )
                )
            },
            format="multipart",
        )
    assert failed_upgrade.status_code == 400
    assert CalendarPackage.objects.filter(
        calendar_year=1405, package_version="1.0.0", is_active=True
    ).exists()
    assert CalendarPackage.objects.filter(calendar_year=1405).count() == 1


@pytest.mark.django_db
def test_calendar_package_import_requires_a_provisioned_trust_anchor() -> None:
    client, _ = _client()
    private_key = Ed25519PrivateKey.generate()
    with override_settings(APPOINTMENT_CALENDAR_PUBLIC_KEYS={}):
        response = client.post(
            "/api/v1/appointments/calendar/packages/",
            {
                "package_file": _upload(
                    _signed_package(year=1405, version="1.0.0", private_key=private_key)
                )
            },
            format="multipart",
        )
    assert response.status_code == 503
    assert CalendarPackage.objects.count() == 0


@pytest.mark.django_db
def test_official_holiday_blocks_booking_until_date_exception_opens_it() -> None:
    client, admin = _client()
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    with override_settings(
        APPOINTMENT_CALENDAR_PUBLIC_KEYS={"test-key": base64.b64encode(public_key).decode()}
    ):
        imported = client.post(
            "/api/v1/appointments/calendar/packages/",
            {
                "package_file": _upload(
                    _signed_package(year=1405, version="1.0.0", private_key=private_key)
                )
            },
            format="multipart",
        )
    assert imported.status_code == 201
    package = CalendarPackage.objects.get(pk=imported.data["id"])
    holiday = CalendarDay.objects.filter(calendar_package=package).order_by("date").first()
    assert holiday is not None and holiday.is_official_holiday

    doctor = Doctor.objects.create(
        first_name="Holiday",
        last_name="Doctor",
        is_active=True,
        created_by=admin,
        updated_by=admin,
    )
    DoctorWeeklySchedule.objects.bulk_create(
        [
            DoctorWeeklySchedule(
                doctor_id=doctor.pk,
                weekday=weekday,
                is_working=True,
                start_time="00:00",
                end_time="23:59",
                updated_by=admin,
            )
            for weekday in range(7)
        ]
    )
    payload = {
        "doctor_id": str(doctor.pk),
        "appointment_date": holiday.date.isoformat(),
        "start_time": "09:00:00",
        "temporary_patient_info": {"first_name": "Holiday", "last_name": "Visitor"},
    }

    blocked = client.post("/api/v1/appointments/", payload, format="json")
    assert blocked.status_code == 409

    DoctorScheduleException.objects.create(
        doctor_id=doctor.pk,
        exception_date=holiday.date,
        is_working=True,
        start_time="09:00",
        end_time="17:00",
        created_by=admin,
        updated_by=admin,
        reason="Special opening",
    )
    opened = client.post("/api/v1/appointments/", payload, format="json")
    assert opened.status_code == 201


@pytest.mark.django_db
def test_newer_calendar_package_activates_and_downgrade_is_rejected() -> None:
    client, _ = _client()
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    with override_settings(
        APPOINTMENT_CALENDAR_PUBLIC_KEYS={"test-key": base64.b64encode(public_key).decode()}
    ):
        first = client.post(
            "/api/v1/appointments/calendar/packages/",
            {
                "package_file": _upload(
                    _signed_package(year=1405, version="1.0.0", private_key=private_key)
                )
            },
            format="multipart",
        )
        second = client.post(
            "/api/v1/appointments/calendar/packages/",
            {
                "package_file": _upload(
                    _signed_package(year=1405, version="1.1.0", private_key=private_key)
                )
            },
            format="multipart",
        )
        downgrade = client.post(
            "/api/v1/appointments/calendar/packages/",
            {
                "package_file": _upload(
                    _signed_package(year=1405, version="1.0.1", private_key=private_key)
                )
            },
            format="multipart",
        )

    assert first.status_code == 201
    assert second.status_code == 201
    second_data = second.data
    assert second_data is not None
    assert downgrade.status_code == 400
    assert CalendarPackage.objects.filter(calendar_year=1405).count() == 2
    assert CalendarPackage.objects.filter(
        calendar_year=1405, package_version="1.0.0", is_active=False
    ).exists()
    assert CalendarPackage.objects.filter(
        calendar_year=1405, package_version="1.1.0", is_active=True
    ).exists()
    upgrade_event = AuditEvent.objects.get(
        action="appointments.calendar.package_imported",
        object_id=str(second_data["id"]),
    )
    before_data = upgrade_event.before_data
    after_data = upgrade_event.after_data
    assert before_data is not None
    assert after_data is not None
    assert before_data["package_version"] == "1.0.0"
    assert after_data["package_version"] == "1.1.0"


@pytest.mark.django_db
def test_invalid_configured_public_key_is_reported_as_service_unavailable() -> None:
    client, _ = _client()
    private_key = Ed25519PrivateKey.generate()
    package = _signed_package(year=1405, version="1.0.0", private_key=private_key)
    with override_settings(APPOINTMENT_CALENDAR_PUBLIC_KEYS={"test-key": "not-base64"}):
        response = client.post(
            "/api/v1/appointments/calendar/packages/",
            {"package_file": _upload(package)},
            format="multipart",
        )

    assert response.status_code == 503
    assert CalendarPackage.objects.filter(calendar_year=1405).count() == 0


@pytest.mark.django_db
def test_booking_serializes_with_calendar_package_activation() -> None:
    from dr_saadat.apps.appointments.application.schedule_rules import (
        assert_within_doctor_schedule,
    )

    _, admin = _client()
    doctor = Doctor.objects.create(
        first_name="Calendar",
        last_name="Lock",
        is_active=True,
        created_by=admin,
        updated_by=admin,
    )
    appointment_date = date(2026, 12, 15)
    DoctorWeeklySchedule.objects.create(
        doctor_id=doctor.pk,
        weekday=appointment_date.weekday(),
        is_working=True,
        start_time=time(9, 0),
        end_time=time(17, 0),
        updated_by=admin,
    )

    with patch(
        "dr_saadat.apps.appointments.application.schedule_rules.lock_calendar_year"
    ) as calendar_lock:
        assert_within_doctor_schedule(
            doctor_id=doctor.pk,
            appointment_date=appointment_date,
            start_time=time(10, 0),
            duration_minutes=30,
        )

    calendar_lock.assert_called_once_with(1405)


@pytest.mark.django_db
def test_official_1406_nowruz_boundary_round_trips_without_timezone_shift() -> None:
    client, _ = _client()

    first_day = client.get(
        "/api/v1/appointments/calendar/convert/?jalali_date=1406-01-01"
    )
    assert first_day.status_code == 200
    assert first_day.data == {
        "jalali_date": "1406-01-01",
        "gregorian_date": "2027-03-21",
    }

    previous_day = client.get(
        "/api/v1/appointments/calendar/convert/?gregorian_date=2027-03-20"
    )
    assert previous_day.status_code == 200
    assert previous_day.data["jalali_date"] == "1405-12-29"
