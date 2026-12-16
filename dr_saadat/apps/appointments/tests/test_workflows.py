"""Regression tests for appointment linking, replacement rescheduling and follow-up history."""

from datetime import UTC, datetime, timedelta
from datetime import timezone as datetime_timezone
from typing import Any
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from dr_saadat.apps.appointments.models import Appointment, AppointmentHistory, DoctorWeeklySchedule
from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.workforce.models import Doctor

User = get_user_model()


def _admin() -> tuple[Any, APIClient]:
    user = User.objects.create_superuser(
        username=f"workflow-admin-{User.objects.count()}",
        password="Strong-test-password-123",
    )
    client = APIClient()
    client.force_authenticate(user=user)
    return user, client


def _client_with_permissions(*codes: str) -> APIClient:
    user = User.objects.create_user(
        username=f"workflow-user-{User.objects.count()}",
        password="Strong-test-password-123",
    )
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(
        code=f"workflow-role-{User.objects.count()}",
        name="Workflow test role",
    )
    role.permissions.set(PermissionCode.objects.filter(code__in=codes))
    profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _doctor(actor: Any) -> Doctor:
    doctor = Doctor.objects.create(
        first_name="Sara",
        last_name=f"WorkflowDoctor{Doctor.objects.count()}",
        is_active=True,
        created_by=actor,
        updated_by=actor,
    )
    DoctorWeeklySchedule.objects.bulk_create(
        [
            DoctorWeeklySchedule(
                doctor_id=doctor.pk,
                weekday=weekday,
                is_working=True,
                start_time="00:00",
                end_time="23:59",
                updated_by=actor,
            )
            for weekday in range(7)
        ]
    )
    return doctor


def _patient(actor: Any) -> Patient:
    number = Patient.objects.count() + 1
    return Patient.objects.create(
        file_number=f"{number:08d}",
        alternate_identifier=f"APT-WF-{number}",
        first_name="Nima",
        last_name="Patient",
        created_by=actor,
        updated_by=actor,
    )


def _create(
    client: APIClient,
    doctor: Doctor,
    patient: Patient,
    *,
    day: Any,
    start: str = "09:00:00",
    duration: int = 30,
) -> dict[str, Any]:
    response = client.post(
        "/api/v1/appointments/",
        {
            "patient_id": str(patient.pk),
            "doctor_id": str(doctor.pk),
            "appointment_date": day.isoformat(),
            "start_time": start,
            "duration_minutes": duration,
            "reason": "Check-up",
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    return response.data


@pytest.mark.django_db
def test_temporary_appointment_links_to_patient_and_preserves_original_snapshot() -> None:
    admin, client = _admin()
    doctor = _doctor(admin)
    patient = _patient(admin)
    day = timezone.localdate() + timedelta(days=10)
    created = client.post(
        "/api/v1/appointments/",
        {
            "doctor_id": str(doctor.pk),
            "appointment_date": day.isoformat(),
            "start_time": "09:00:00",
            "temporary_patient_info": {
                "first_name": "Temporary",
                "alternate_identifier": "TEST-FOREIGN-ID",
                "last_name": "Person",
                "mobile": "09120000000",
                "landline": "02112345678",
            },
        },
        format="json",
    )
    assert created.status_code == 201
    appointment_id = created.data["id"]

    linked = client.post(
        f"/api/v1/appointments/{appointment_id}/link-patient/",
        {"patient_id": str(patient.pk), "note": "Matched during reception review."},
        format="json",
    )

    assert linked.status_code == 200
    appointment = Appointment.objects.get(pk=appointment_id)
    assert appointment.patient_id == patient.pk
    assert appointment.temporary_patient_info == {}
    history = AppointmentHistory.objects.get(
        appointment=appointment, change_type=AppointmentHistory.ChangeType.PATIENT_LINK
    )
    assert history.new_value == str(patient.pk)
    assert history.temporary_patient_snapshot == {
        "first_name": "Temporary",
        "last_name": "Person",
        "mobile": "09120000000",
        "landline": "02112345678",
    }
    assert history.note == "Matched during reception review."
    assert AuditEvent.objects.filter(
        action="appointments.temporary_patient_linked", object_id=str(appointment.pk)
    ).exists()


@pytest.mark.django_db
def test_temporary_appointment_cannot_link_to_missing_patient() -> None:
    admin, client = _admin()
    doctor = _doctor(admin)
    day = timezone.localdate() + timedelta(days=10)
    created = client.post(
        "/api/v1/appointments/",
        {
            "doctor_id": str(doctor.pk),
            "appointment_date": day.isoformat(),
            "start_time": "09:00:00",
            "temporary_patient_info": {
                "first_name": "Temp",
                "last_name": "Patient",
                "alternate_identifier": "TEST-FOREIGN-ID",
            },
        },
        format="json",
    )
    assert created.status_code == 201

    response = client.post(
        f"/api/v1/appointments/{created.data['id']}/link-patient/",
        {"patient_id": "00000000-0000-4000-8000-000000000099"},
        format="json",
    )

    assert response.status_code == 400
    appointment = Appointment.objects.get(pk=created.data["id"])
    assert appointment.patient_id is None
    assert appointment.temporary_patient_info["first_name"] == "Temp"
    assert not appointment.history.filter(
        change_type=AppointmentHistory.ChangeType.PATIENT_LINK
    ).exists()


@pytest.mark.django_db
def test_reschedule_creates_replacement_and_releases_original_slot() -> None:
    admin, client = _admin()
    doctor = _doctor(admin)
    patient = _patient(admin)
    other_patient = _patient(admin)
    day = timezone.localdate() + timedelta(days=12)
    created = _create(client, doctor, patient, day=day)
    original_id = created["id"]

    response = client.post(
        f"/api/v1/appointments/{original_id}/reschedule/",
        {
            "appointment_date": (day + timedelta(days=1)).isoformat(),
            "start_time": "10:00:00",
            "note": "Patient requested another day.",
        },
        format="json",
    )

    assert response.status_code == 201, response.data
    original = Appointment.objects.get(pk=original_id)
    replacement = Appointment.objects.get(pk=response.data["replacement"]["id"])
    assert original.status == Appointment.Status.RESCHEDULED
    assert original.rescheduled_to_id == replacement.pk
    assert replacement.rescheduled_from.pk == original.pk
    assert replacement.patient_id == patient.pk
    assert replacement.status == Appointment.Status.SCHEDULED
    assert replacement.appointment_number != original.appointment_number
    assert original.history.filter(
        change_type=AppointmentHistory.ChangeType.STATUS,
        old_value=Appointment.Status.SCHEDULED,
        new_value=Appointment.Status.RESCHEDULED,
        note="Patient requested another day.",
    ).exists()

    reused = _create(client, doctor, other_patient, day=day)
    assert reused["status"] == Appointment.Status.SCHEDULED


@pytest.mark.django_db
def test_failed_reschedule_keeps_original_appointment_unchanged() -> None:
    admin, client = _admin()
    doctor = _doctor(admin)
    first_patient, second_patient = _patient(admin), _patient(admin)
    day = timezone.localdate() + timedelta(days=14)
    original = _create(client, doctor, first_patient, day=day)
    occupied = _create(
        client, doctor, second_patient, day=day + timedelta(days=1), start="10:00:00"
    )

    response = client.post(
        f"/api/v1/appointments/{original['id']}/reschedule/",
        {
            "appointment_date": (day + timedelta(days=1)).isoformat(),
            "start_time": "10:00:00",
        },
        format="json",
    )

    assert response.status_code == 409
    unchanged = Appointment.objects.get(pk=original["id"])
    assert unchanged.status == Appointment.Status.SCHEDULED
    assert unchanged.rescheduled_to_id is None
    assert Appointment.objects.filter(pk=occupied["id"]).exists()


@pytest.mark.django_db
def test_appointment_can_be_reassigned_to_another_active_doctor() -> None:
    admin, client = _admin()
    doctor, new_doctor = _doctor(admin), _doctor(admin)
    patient = _patient(admin)
    day = timezone.localdate() + timedelta(days=16)
    created = _create(client, doctor, patient, day=day)

    response = client.post(
        f"/api/v1/appointments/{created['id']}/reschedule/",
        {
            "appointment_date": (day + timedelta(days=1)).isoformat(),
            "start_time": "10:00:00",
            "doctor_id": str(new_doctor.pk),
        },
        format="json",
    )

    assert response.status_code == 201, response.data
    original = Appointment.objects.get(pk=created["id"])
    replacement = Appointment.objects.get(pk=response.data["replacement"]["id"])
    assert original.status == Appointment.Status.RESCHEDULED
    assert replacement.doctor_id == new_doctor.pk
    event = AuditEvent.objects.get(action="appointments.rescheduled", object_id=str(original.pk))
    before = event.before_data if isinstance(event.before_data, dict) else {}
    after = event.after_data if isinstance(event.after_data, dict) else {}
    assert before["doctor_id"] == str(doctor.pk)
    assert after["replacement_doctor_id"] == str(new_doctor.pk)


@pytest.mark.django_db
def test_followup_notes_are_append_only_even_when_status_does_not_change() -> None:
    admin, client = _admin()
    doctor = _doctor(admin)
    patient = _patient(admin)
    day = timezone.localdate() + timedelta(days=18)
    created = _create(client, doctor, patient, day=day)
    appointment_id = created["id"]

    changed = client.patch(
        f"/api/v1/appointments/{appointment_id}/",
        {
            "followup_status": Appointment.FollowupStatus.CONTACTED,
            "followup_note": "Called; patient answered.",
        },
        format="json",
    )
    assert changed.status_code == 200
    noted = client.patch(
        f"/api/v1/appointments/{appointment_id}/",
        {"followup_note": "Patient asked us to call again tomorrow."},
        format="json",
    )
    assert noted.status_code == 200

    history = AppointmentHistory.objects.filter(
        appointment_id=appointment_id,
        change_type=AppointmentHistory.ChangeType.FOLLOWUP,
    ).order_by("changed_at", "pk")
    assert history.count() == 3
    assert history[1].old_value == Appointment.FollowupStatus.NOT_CONTACTED
    assert history[1].new_value == Appointment.FollowupStatus.CONTACTED
    assert history[1].note == "Called; patient answered."
    assert history[2].old_value == history[2].new_value == Appointment.FollowupStatus.CONTACTED
    assert history[2].note == "Patient asked us to call again tomorrow."


@pytest.mark.django_db
def test_patient_upcoming_endpoint_excludes_past_cancelled_and_rescheduled_originals() -> None:
    admin, client = _admin()
    doctor = _doctor(admin)
    patient = _patient(admin)
    today = timezone.localdate()

    past = _create(client, doctor, patient, day=today - timedelta(days=1))
    scheduled = _create(client, doctor, patient, day=today + timedelta(days=1))
    confirmed = _create(client, doctor, patient, day=today + timedelta(days=2))
    cancelled = _create(client, doctor, patient, day=today + timedelta(days=3))
    moved = _create(client, doctor, patient, day=today + timedelta(days=4))

    client.patch(
        f"/api/v1/appointments/{confirmed['id']}/",
        {"status": Appointment.Status.CONFIRMED},
        format="json",
    )
    client.post(f"/api/v1/appointments/{cancelled['id']}/cancel/")
    replacement = client.post(
        f"/api/v1/appointments/{moved['id']}/reschedule/",
        {
            "appointment_date": (today + timedelta(days=5)).isoformat(),
            "start_time": "11:00:00",
        },
        format="json",
    )
    assert replacement.status_code == 201

    response = client.get(f"/api/v1/appointments/patients/{patient.pk}/upcoming/")

    assert response.status_code == 200
    result_ids = {item["id"] for item in response.data["results"]}
    assert result_ids == {
        scheduled["id"],
        confirmed["id"],
        replacement.data["replacement"]["id"],
    }
    assert past["id"] not in result_ids
    assert cancelled["id"] not in result_ids
    assert moved["id"] not in result_ids

    url = f"/api/v1/appointments/patients/{patient.pk}/upcoming/"
    cutoff = (today + timedelta(days=2)).isoformat()
    inclusive = client.get(
        url, {key: str(value) for key, value in ({"from_date": cutoff, "page_size": 1}).items()}
    )
    assert inclusive.status_code == 200
    assert inclusive.data["count"] == 2
    assert [item["id"] for item in inclusive.data["results"]] == [confirmed["id"]]
    assert client.get(url, {"from_date": "2027-02-31"}).status_code == 400


@pytest.mark.django_db
def test_patient_link_and_reschedule_require_separate_permissions() -> None:
    admin, admin_client = _admin()
    doctor = _doctor(admin)
    patient = _patient(admin)
    day = timezone.localdate() + timedelta(days=20)
    created = _create(admin_client, doctor, patient, day=day)
    limited = _client_with_permissions("appointments.read", "patients.read")

    link = limited.post(
        f"/api/v1/appointments/{created['id']}/link-patient/",
        {"patient_id": str(patient.pk)},
        format="json",
    )
    reschedule = limited.post(
        f"/api/v1/appointments/{created['id']}/reschedule/",
        {
            "appointment_date": (day + timedelta(days=1)).isoformat(),
            "start_time": "10:00:00",
        },
        format="json",
    )

    assert link.status_code == 403
    assert reschedule.status_code == 403
    unchanged = Appointment.objects.get(pk=created["id"])
    assert unchanged.status == Appointment.Status.SCHEDULED
    assert unchanged.rescheduled_to_id is None


@pytest.mark.django_db
def test_upcoming_appointments_and_jalali_conversion_respect_local_midnight_boundary() -> None:
    admin, client = _admin()
    doctor = _doctor(admin)
    patient = _patient(admin)
    local_day = timezone.localdate().replace(year=2026, month=3, day=21)
    just_before_midnight = _create(
        client, doctor, patient, day=local_day, start="00:10:00", duration=1
    )
    just_after_midnight = _create(
        client, doctor, patient, day=local_day, start="00:30:00", duration=1
    )
    local_tz = datetime_timezone(timedelta(hours=3, minutes=30))
    fixed_utc_now = datetime(2026, 3, 20, 20, 45, tzinfo=UTC)

    with (
        timezone.override(local_tz),
        patch("django.utils.timezone.now", return_value=fixed_utc_now),
    ):
        upcoming = client.get(f"/api/v1/appointments/patients/{patient.pk}/upcoming/")
        converted = client.get("/api/v1/appointments/calendar/convert/?gregorian_date=2026-03-20")

    assert upcoming.status_code == 200
    assert {item["id"] for item in upcoming.data["results"]} == {just_after_midnight["id"]}
    assert just_before_midnight["id"] not in {item["id"] for item in upcoming.data["results"]}
    assert converted.status_code == 200
    assert converted.data == {
        "jalali_date": "1404-12-29",
        "gregorian_date": "2026-03-20",
    }
    assert Appointment.objects.get(pk=just_after_midnight["id"]).appointment_date == local_day


@pytest.mark.django_db
def test_one_minute_is_the_default_and_minimum_appointment_duration() -> None:
    admin, client = _admin()
    doctor = _doctor(admin)
    first_patient, second_patient = _patient(admin), _patient(admin)
    day = timezone.localdate() + timedelta(days=22)

    explicit_minimum = client.post(
        "/api/v1/appointments/",
        {
            "patient_id": str(first_patient.pk),
            "doctor_id": str(doctor.pk),
            "appointment_date": day.isoformat(),
            "start_time": "09:00:00",
            "duration_minutes": 1,
        },
        format="json",
    )
    defaulted = client.post(
        "/api/v1/appointments/",
        {
            "patient_id": str(second_patient.pk),
            "doctor_id": str(doctor.pk),
            "appointment_date": day.isoformat(),
            "start_time": "10:00:00",
        },
        format="json",
    )
    invalid = client.post(
        "/api/v1/appointments/",
        {
            "patient_id": str(second_patient.pk),
            "doctor_id": str(doctor.pk),
            "appointment_date": day.isoformat(),
            "start_time": "11:00:00",
            "duration_minutes": 0,
        },
        format="json",
    )
    replacement = client.post(
        f"/api/v1/appointments/{explicit_minimum.data['id']}/reschedule/",
        {
            "appointment_date": (day + timedelta(days=1)).isoformat(),
            "start_time": "09:00:00",
            "duration_minutes": 1,
        },
        format="json",
    )

    assert explicit_minimum.status_code == 201
    assert explicit_minimum.data["duration_minutes"] == 1
    assert defaulted.status_code == 201
    assert defaulted.data["duration_minutes"] == 1
    assert invalid.status_code == 400
    assert replacement.status_code == 201
    assert replacement.data["replacement"]["duration_minutes"] == 1


@pytest.mark.django_db
def test_eight_hours_is_the_maximum_appointment_duration() -> None:
    admin, client = _admin()
    doctor = _doctor(admin)
    maximum_patient, excessive_patient = _patient(admin), _patient(admin)
    day = timezone.localdate() + timedelta(days=30)

    maximum = _create(client, doctor, maximum_patient, day=day, start="15:59:00", duration=480)
    excessive = client.post(
        "/api/v1/appointments/",
        {
            "patient_id": str(excessive_patient.pk),
            "doctor_id": str(doctor.pk),
            "appointment_date": (day + timedelta(days=1)).isoformat(),
            "start_time": "09:00:00",
            "duration_minutes": 481,
        },
        format="json",
    )

    assert maximum["duration_minutes"] == 480
    assert excessive.status_code == 400


@pytest.mark.django_db
def test_minute_granularity_allows_adjacent_slots_and_rejects_overlap() -> None:
    admin, client = _admin()
    doctor = _doctor(admin)
    first_patient, overlap_patient, adjacent_patient = (
        _patient(admin),
        _patient(admin),
        _patient(admin),
    )
    day = timezone.localdate() + timedelta(days=31)
    _create(client, doctor, first_patient, day=day, start="09:00:00", duration=2)

    overlap = client.post(
        "/api/v1/appointments/",
        {
            "patient_id": str(overlap_patient.pk),
            "doctor_id": str(doctor.pk),
            "appointment_date": day.isoformat(),
            "start_time": "09:01:00",
            "duration_minutes": 1,
        },
        format="json",
    )
    adjacent = client.post(
        "/api/v1/appointments/",
        {
            "patient_id": str(adjacent_patient.pk),
            "doctor_id": str(doctor.pk),
            "appointment_date": day.isoformat(),
            "start_time": "09:02:00",
            "duration_minutes": 1,
        },
        format="json",
    )

    assert overlap.status_code == 409
    assert adjacent.status_code == 201
