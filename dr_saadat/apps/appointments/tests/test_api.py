"""Appointment API regression tests."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.db import close_old_connections
from rest_framework.test import APIClient

from dr_saadat.apps.appointments.api.schedule_serializers import ScheduleIntervalSerializer
from dr_saadat.apps.appointments.models import (
    Appointment,
    AppointmentHistory,
    AppointmentNumberSequence,
    AppointmentSchedulingPolicy,
    DoctorScheduleException,
    DoctorWeeklySchedule,
)
from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.workforce.models import Doctor

User = get_user_model()


def _client_with_permissions(*codes: str) -> APIClient:
    user = User.objects.create_user(
        username=f"appointment-user-{User.objects.count()}",
        password="Strong-test-password-123",
    )
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(
        code=f"appointment_test_{User.objects.count()}", name="Appointment test"
    )
    role.permissions.set(PermissionCode.objects.filter(code__in=codes))
    profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _doctor(actor: Any, *, active: bool = True) -> Doctor:
    doctor = Doctor.objects.create(
        first_name="Sara",
        last_name=f"Doctor{Doctor.objects.count()}",
        is_active=active,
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
        alternate_identifier=f"APT-PAT-{number}",
        first_name="Ali",
        last_name="Patient",
        created_by=actor,
        updated_by=actor,
    )


def _payload(doctor: Doctor, patient: Patient, **overrides: Any) -> dict[str, Any]:
    return {
        "patient_id": str(patient.pk),
        "doctor_id": str(doctor.pk),
        "appointment_date": "2027-01-15",
        "start_time": "09:00:00",
        "duration_minutes": 30,
        **overrides,
    }


@pytest.mark.django_db
def test_appointment_create_generates_number_and_audits_without_contact_data() -> None:
    admin = User.objects.create_superuser(
        username="appointment-admin", password="Strong-test-password-123"
    )
    doctor, patient = _doctor(admin), _patient(admin)
    client = APIClient()
    client.force_authenticate(user=admin)

    response = client.post("/api/v1/appointments/", _payload(doctor, patient), format="json")

    assert response.status_code == 201
    appointment = Appointment.objects.get(pk=response.data["id"])
    assert appointment.appointment_number == "0000000001"
    assert appointment.created_by == admin
    assert appointment.patient_id == patient.pk
    assert response.data["doctor"]["id"] == str(doctor.pk)
    assert appointment.history.count() == 2
    event = AuditEvent.objects.get(action="appointments.created", object_id=str(appointment.pk))
    audit_data = event.after_data if isinstance(event.after_data, dict) else {}
    assert "patient_id" in audit_data
    assert "temporary_patient_info" not in audit_data


@pytest.mark.django_db
def test_temporary_patient_can_be_booked_without_creating_patient_record() -> None:
    admin = User.objects.create_superuser(
        username="temporary-appointment-admin", password="Strong-test-password-123"
    )
    doctor = _doctor(admin)
    client = APIClient()
    client.force_authenticate(user=admin)
    response = client.post(
        "/api/v1/appointments/",
        {
            "doctor_id": str(doctor.pk),
            "appointment_date": "2027-01-15",
            "start_time": "10:00:00",
            "temporary_patient_info": {
                "first_name": "Temporary",
                "last_name": "Visitor",
                "mobile": "09120000000",
            },
        },
        format="json",
    )
    assert response.status_code == 201
    appointment = Appointment.objects.get(pk=response.data["id"])
    assert appointment.patient_id is None
    assert appointment.temporary_patient_info["first_name"] == "Temporary"
    assert Patient.objects.count() == 0


@pytest.mark.django_db
def test_overlapping_slots_conflict_but_adjacent_and_other_doctor_slots_are_allowed() -> None:
    admin = User.objects.create_superuser(
        username="appointment-overlap-admin", password="Strong-test-password-123"
    )
    doctor, other_doctor = _doctor(admin), _doctor(admin)
    first_patient, second_patient, third_patient = (
        _patient(admin),
        _patient(admin),
        _patient(admin),
    )
    client = APIClient()
    client.force_authenticate(user=admin)

    first = client.post("/api/v1/appointments/", _payload(doctor, first_patient), format="json")
    assert first.status_code == 201
    overlap = client.post(
        "/api/v1/appointments/",
        _payload(doctor, second_patient, start_time="09:29:00"),
        format="json",
    )
    assert overlap.status_code == 409
    assert Appointment.objects.count() == 1

    adjacent = client.post(
        "/api/v1/appointments/",
        _payload(doctor, second_patient, start_time="09:30:00"),
        format="json",
    )
    assert adjacent.status_code == 201
    other_slot = client.post(
        "/api/v1/appointments/",
        _payload(other_doctor, third_patient, start_time="09:00:00"),
        format="json",
    )
    assert other_slot.status_code == 201


@pytest.mark.django_db
def test_cancellation_releases_the_doctor_time_slot() -> None:
    admin = User.objects.create_superuser(
        username="appointment-cancel-admin", password="Strong-test-password-123"
    )
    doctor = _doctor(admin)
    first_patient, second_patient = _patient(admin), _patient(admin)
    client = APIClient()
    client.force_authenticate(user=admin)
    created = client.post("/api/v1/appointments/", _payload(doctor, first_patient), format="json")

    cancelled = client.post(f"/api/v1/appointments/{created.data['id']}/cancel/")
    assert cancelled.status_code == 200
    assert cancelled.data["status"] == Appointment.Status.CANCELLED
    replacement = client.post(
        "/api/v1/appointments/", _payload(doctor, second_patient), format="json"
    )
    assert replacement.status_code == 201


@pytest.mark.django_db
def test_followup_and_appointment_status_have_separate_history() -> None:
    admin = User.objects.create_superuser(
        username="appointment-history-admin", password="Strong-test-password-123"
    )
    doctor, patient = _doctor(admin), _patient(admin)
    client = APIClient()
    client.force_authenticate(user=admin)
    created = client.post("/api/v1/appointments/", _payload(doctor, patient), format="json")
    appointment_id = created.data["id"]

    followup = client.patch(
        f"/api/v1/appointments/{appointment_id}/",
        {"followup_status": Appointment.FollowupStatus.CONTACTED},
        format="json",
    )
    assert followup.status_code == 200
    confirmed = client.patch(
        f"/api/v1/appointments/{appointment_id}/",
        {"status": Appointment.Status.CONFIRMED},
        format="json",
    )
    assert confirmed.status_code == 200

    history = list(AppointmentHistory.objects.filter(appointment_id=appointment_id))
    assert {item.change_type for item in history} == {
        AppointmentHistory.ChangeType.STATUS,
        AppointmentHistory.ChangeType.FOLLOWUP,
    }
    assert AppointmentHistory.objects.filter(
        appointment_id=appointment_id,
        change_type=AppointmentHistory.ChangeType.FOLLOWUP,
        old_value=Appointment.FollowupStatus.NOT_CONTACTED,
        new_value=Appointment.FollowupStatus.CONTACTED,
    ).exists()
    assert AppointmentHistory.objects.filter(
        appointment_id=appointment_id,
        change_type=AppointmentHistory.ChangeType.STATUS,
        old_value=Appointment.Status.SCHEDULED,
        new_value=Appointment.Status.CONFIRMED,
    ).exists()


@pytest.mark.django_db
def test_cancellation_requires_its_own_permission() -> None:
    admin = User.objects.create_superuser(
        username="appointment-permission-admin", password="Strong-test-password-123"
    )
    doctor, patient = _doctor(admin), _patient(admin)
    creator = APIClient()
    creator.force_authenticate(user=admin)
    created = creator.post("/api/v1/appointments/", _payload(doctor, patient), format="json")

    updater = _client_with_permissions("appointments.update")
    denied = updater.post(f"/api/v1/appointments/{created.data['id']}/cancel/")
    assert denied.status_code == 403
    assert Appointment.objects.get(pk=created.data["id"]).status == Appointment.Status.SCHEDULED


@pytest.mark.django_db
def test_inactive_doctor_is_rejected_but_existing_patient_can_be_booked() -> None:
    admin = User.objects.create_superuser(
        username="appointment-reference-admin", password="Strong-test-password-123"
    )
    inactive_doctor, active_doctor = _doctor(admin, active=False), _doctor(admin)
    patient = _patient(admin)
    client = APIClient()
    client.force_authenticate(user=admin)

    inactive = client.post(
        "/api/v1/appointments/",
        _payload(inactive_doctor, patient),
        format="json",
    )
    valid = client.post(
        "/api/v1/appointments/",
        _payload(active_doctor, patient),
        format="json",
    )
    assert inactive.status_code == 400
    assert valid.status_code == 201
    assert Appointment.objects.count() == 1


@pytest.mark.django_db
def test_patient_duplicate_same_time_is_rejected_even_for_another_doctor() -> None:
    admin = User.objects.create_superuser(
        username="appointment-duplicate-admin", password="Strong-test-password-123"
    )
    first_doctor, second_doctor = _doctor(admin), _doctor(admin)
    patient = _patient(admin)
    client = APIClient()
    client.force_authenticate(user=admin)
    assert (
        client.post(
            "/api/v1/appointments/", _payload(first_doctor, patient), format="json"
        ).status_code
        == 201
    )
    duplicate = client.post(
        "/api/v1/appointments/", _payload(second_doctor, patient), format="json"
    )
    assert duplicate.status_code == 409


@pytest.mark.django_db
def test_invalid_duration_and_unknown_fields_are_rejected() -> None:
    admin = User.objects.create_superuser(
        username="appointment-validation-admin", password="Strong-test-password-123"
    )
    doctor, patient = _doctor(admin), _patient(admin)
    client = APIClient()
    client.force_authenticate(user=admin)
    invalid_duration = client.post(
        "/api/v1/appointments/",
        _payload(doctor, patient, duration_minutes=0),
        format="json",
    )
    excessive_duration = client.post(
        "/api/v1/appointments/",
        _payload(doctor, patient, duration_minutes=481),
        format="json",
    )
    second_precision_time = client.post(
        "/api/v1/appointments/",
        _payload(doctor, patient, start_time="09:00:30"),
        format="json",
    )
    unknown_field = client.post(
        "/api/v1/appointments/",
        _payload(doctor, patient, created_by=admin.pk),
        format="json",
    )
    assert invalid_duration.status_code == 400
    assert excessive_duration.status_code == 400
    assert second_precision_time.status_code == 400
    assert unknown_field.status_code == 400
    assert Appointment.objects.count() == 0


def test_schedule_interval_serializer_rejects_second_precision_times() -> None:
    serializer = ScheduleIntervalSerializer(
        data={"is_working": True, "start_time": "09:00:30", "end_time": "17:00"}
    )
    assert not serializer.is_valid()
    assert "start_time" in serializer.errors


@pytest.mark.django_db
def test_appointment_permissions_are_explicit() -> None:
    reader = _client_with_permissions("appointments.read")
    assert reader.get("/api/v1/appointments/").status_code == 200
    assert reader.post("/api/v1/appointments/", {}).status_code == 403

    no_permissions = _client_with_permissions("patients.read")
    assert no_permissions.get("/api/v1/appointments/").status_code == 403


@pytest.mark.django_db
def test_appointment_cannot_extend_into_the_next_day() -> None:
    admin = User.objects.create_superuser(
        username="appointment-midnight-admin",
        password="Strong-test-password-123",
    )
    doctor, patient = _doctor(admin), _patient(admin)
    client = APIClient()
    client.force_authenticate(user=admin)
    response = client.post(
        "/api/v1/appointments/",
        _payload(doctor, patient, start_time="23:45:00", duration_minutes=30),
        format="json",
    )
    assert response.status_code == 409
    assert Appointment.objects.count() == 0


@pytest.mark.django_db
def test_moving_appointment_into_an_occupied_slot_is_rejected() -> None:
    admin = User.objects.create_superuser(
        username="appointment-reschedule-conflict-admin",
        password="Strong-test-password-123",
    )
    doctor = _doctor(admin)
    first_patient, second_patient = _patient(admin), _patient(admin)
    client = APIClient()
    client.force_authenticate(user=admin)
    first = client.post(
        "/api/v1/appointments/",
        _payload(doctor, first_patient, start_time="09:00:00"),
        format="json",
    )
    second = client.post(
        "/api/v1/appointments/",
        _payload(doctor, second_patient, start_time="10:00:00"),
        format="json",
    )
    assert first.status_code == second.status_code == 201

    moved = client.post(
        f"/api/v1/appointments/{second.data['id']}/reschedule/",
        {"appointment_date": "2027-01-15", "start_time": "09:15:00"},
        format="json",
    )
    assert moved.status_code == 409
    unchanged = Appointment.objects.get(pk=second.data["id"])
    assert unchanged.start_time.isoformat() == "10:00:00"


@pytest.mark.django_db
def test_booking_an_existing_patient_requires_patient_read_permission() -> None:
    admin = User.objects.create_superuser(
        username="appointment-patient-read-admin",
        password="Strong-test-password-123",
    )
    doctor, patient = _doctor(admin), _patient(admin)
    client = _client_with_permissions("appointments.create")
    denied = client.post(
        "/api/v1/appointments/",
        _payload(doctor, patient),
        format="json",
    )
    assert denied.status_code == 403
    assert Appointment.objects.count() == 0

    temporary = client.post(
        "/api/v1/appointments/",
        {
            "doctor_id": str(doctor.pk),
            "appointment_date": "2027-01-15",
            "start_time": "11:00:00",
            "temporary_patient_info": {"first_name": "Walk", "last_name": "In"},
        },
        format="json",
    )
    assert temporary.status_code == 201


@pytest.mark.django_db(transaction=True)
def test_concurrent_bookings_for_one_doctor_cannot_take_the_same_slot() -> None:
    admin = User.objects.create_superuser(
        username="appointment-concurrency-admin",
        password="Strong-test-password-123",
    )
    doctor = _doctor(admin)
    first_patient, second_patient = _patient(admin), _patient(admin)
    barrier = Barrier(2)

    def book(patient: Patient) -> int:
        close_old_connections()
        client = APIClient()
        client.force_authenticate(user=admin)
        barrier.wait(timeout=10)
        try:
            response = client.post(
                "/api/v1/appointments/",
                _payload(doctor, patient),
                format="json",
            )
            return response.status_code
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(book, [first_patient, second_patient]))

    assert sorted(results) == [201, 409]
    assert Appointment.objects.filter(doctor_id=doctor.pk).count() == 1


@pytest.mark.django_db
def test_appointment_number_sequence_is_recreated_when_missing() -> None:
    admin = User.objects.create_superuser(
        username="appointment-sequence-recovery-admin",
        password="Strong-test-password-123",
    )
    doctor, patient = _doctor(admin), _patient(admin)
    AppointmentNumberSequence.objects.filter(pk=1).delete()

    client = APIClient()
    client.force_authenticate(user=admin)
    response = client.post(
        "/api/v1/appointments/",
        _payload(doctor, patient),
        format="json",
    )

    assert response.status_code == 201
    assert response.data["appointment_number"] == "0000000001"


@pytest.mark.django_db
def test_doctor_weekly_schedule_requires_all_seven_days_and_has_manage_permission() -> None:
    admin = User.objects.create_superuser(
        username="schedule-admin", password="Strong-test-password-123"
    )
    doctor = _doctor(admin)
    client = APIClient()
    client.force_authenticate(user=admin)

    invalid = client.put(
        f"/api/v1/appointments/schedules/{doctor.pk}/",
        {"days": [{"weekday": 0, "is_working": False}]},
        format="json",
    )
    assert invalid.status_code == 400
    assert DoctorWeeklySchedule.objects.filter(doctor_id=doctor.pk).count() == 7

    days = [
        {
            "weekday": weekday,
            "is_working": weekday != 4,
            "start_time": "08:00" if weekday != 4 else None,
            "end_time": "17:00" if weekday != 4 else None,
            "break_start": "12:00" if weekday != 4 else None,
            "break_end": "13:00" if weekday != 4 else None,
        }
        for weekday in range(7)
    ]
    updated = client.put(
        f"/api/v1/appointments/schedules/{doctor.pk}/",
        {"days": days},
        format="json",
    )
    assert updated.status_code == 200
    assert len(updated.data) == 7
    assert not DoctorWeeklySchedule.objects.get(doctor_id=doctor.pk, weekday=4).is_working
    audit = AuditEvent.objects.get(
        action="appointments.schedule.weekly_replaced", object_id=str(doctor.pk)
    )
    before_data = audit.before_data if isinstance(audit.before_data, dict) else {}
    after_data = audit.after_data if isinstance(audit.after_data, dict) else {}
    assert len(before_data["days"]) == 7
    assert len(after_data["days"]) == 7

    reader = _client_with_permissions("appointments.schedule.read")
    assert reader.get(f"/api/v1/appointments/schedules/{doctor.pk}/").status_code == 200
    assert (
        reader.put(
            f"/api/v1/appointments/schedules/{doctor.pk}/", {"days": days}, format="json"
        ).status_code
        == 403
    )
    no_schedule_permission = _client_with_permissions("patients.read")
    assert (
        no_schedule_permission.get(f"/api/v1/appointments/schedules/{doctor.pk}/").status_code
        == 403
    )


@pytest.mark.django_db
def test_booking_rejects_closed_days_outside_hours_and_break_overlap() -> None:
    admin = User.objects.create_superuser(
        username="schedule-enforcement-admin", password="Strong-test-password-123"
    )
    doctor, patient = _doctor(admin), _patient(admin)
    DoctorWeeklySchedule.objects.filter(doctor_id=doctor.pk, weekday=4).update(
        start_time="08:00",
        end_time="17:00",
        break_start="12:00",
        break_end="13:00",
    )
    client = APIClient()
    client.force_authenticate(user=admin)

    outside = client.post(
        "/api/v1/appointments/",
        _payload(doctor, patient, start_time="07:30:00"),
        format="json",
    )
    during_break = client.post(
        "/api/v1/appointments/",
        _payload(doctor, patient, start_time="12:00:00"),
        format="json",
    )
    assert outside.status_code == 409
    assert during_break.status_code == 409
    assert Appointment.objects.count() == 0

    DoctorWeeklySchedule.objects.filter(doctor_id=doctor.pk, weekday=4).update(
        is_working=False,
        start_time=None,
        end_time=None,
        break_start=None,
        break_end=None,
    )
    closed = client.post(
        "/api/v1/appointments/",
        _payload(doctor, patient, start_time="10:00:00"),
        format="json",
    )
    assert closed.status_code == 409
    assert Appointment.objects.count() == 0

    DoctorWeeklySchedule.objects.filter(doctor_id=doctor.pk, weekday=4).delete()
    unconfigured = client.post(
        "/api/v1/appointments/",
        _payload(doctor, patient, start_time="10:00:00"),
        format="json",
    )
    assert unconfigured.status_code == 409
    assert Appointment.objects.count() == 0


@pytest.mark.django_db
def test_date_exception_overrides_weekly_hours_and_can_close_a_working_day() -> None:
    admin = User.objects.create_superuser(
        username="schedule-exception-admin", password="Strong-test-password-123"
    )
    doctor, patient = _doctor(admin), _patient(admin)
    DoctorWeeklySchedule.objects.filter(doctor_id=doctor.pk, weekday=4).update(
        start_time="08:00", end_time="17:00"
    )
    client = APIClient()
    client.force_authenticate(user=admin)

    closed = client.post(
        f"/api/v1/appointments/schedules/{doctor.pk}/exceptions/",
        {"exception_date": "2027-01-15", "reason": "Clinic closed"},
        format="json",
    )
    assert closed.status_code == 201
    rejected = client.post(
        "/api/v1/appointments/",
        _payload(doctor, patient, start_time="10:00:00"),
        format="json",
    )
    assert rejected.status_code == 409

    opened = client.post(
        f"/api/v1/appointments/schedules/{doctor.pk}/exceptions/",
        {
            "exception_date": "2027-01-15",
            "is_working": True,
            "start_time": "10:00",
            "end_time": "12:00",
            "reason": "Special clinic hours",
        },
        format="json",
    )
    assert opened.status_code == 200
    accepted = client.post(
        "/api/v1/appointments/",
        _payload(doctor, patient, start_time="10:00:00"),
        format="json",
    )
    assert accepted.status_code == 201
    assert DoctorScheduleException.objects.get(
        doctor_id=doctor.pk, exception_date="2027-01-15"
    ).is_working


@pytest.mark.django_db
def test_scheduling_policy_controls_default_duration_and_closed_day_override() -> None:
    admin = User.objects.create_superuser(
        username="schedule-policy-admin", password="Strong-test-password-123"
    )
    doctor, patient = _doctor(admin), _patient(admin)
    DoctorWeeklySchedule.objects.filter(doctor_id=doctor.pk, weekday=4).update(
        is_working=False,
        start_time=None,
        end_time=None,
        break_start=None,
        break_end=None,
    )
    client = APIClient()
    client.force_authenticate(user=admin)

    policy = client.patch(
        "/api/v1/appointments/scheduling-policy/",
        {"default_duration_minutes": 45, "allow_on_non_working_days": True},
        format="json",
    )
    assert policy.status_code == 200
    payload = _payload(doctor, patient, start_time="10:00:00")
    payload.pop("duration_minutes")
    created = client.post("/api/v1/appointments/", payload, format="json")
    assert created.status_code == 201
    assert created.data["duration_minutes"] == 45
    assert AppointmentSchedulingPolicy.objects.get(pk=1).default_duration_minutes == 45


@pytest.mark.django_db
def test_outside_hours_policy_does_not_allow_booking_during_breaks() -> None:
    admin = User.objects.create_superuser(
        username="outside-hours-policy-admin", password="Strong-test-password-123"
    )
    doctor, first_patient, second_patient = (
        _doctor(admin),
        _patient(admin),
        _patient(admin),
    )
    DoctorWeeklySchedule.objects.filter(doctor_id=doctor.pk, weekday=4).update(
        start_time="08:00",
        end_time="17:00",
        break_start="12:00",
        break_end="13:00",
    )
    client = APIClient()
    client.force_authenticate(user=admin)
    policy = client.patch(
        "/api/v1/appointments/scheduling-policy/",
        {"allow_outside_working_hours": True},
        format="json",
    )
    assert policy.status_code == 200

    outside = client.post(
        "/api/v1/appointments/",
        _payload(doctor, first_patient, start_time="07:30:00"),
        format="json",
    )
    during_break = client.post(
        "/api/v1/appointments/",
        _payload(doctor, second_patient, start_time="12:00:00"),
        format="json",
    )
    assert outside.status_code == 201
    assert during_break.status_code == 409


@pytest.mark.django_db
def test_booking_idempotency_replays_the_original_appointment() -> None:
    admin = User.objects.create_superuser(
        username="appointment-idempotency-admin",
        password="Strong-test-password-123",
    )
    doctor, patient = _doctor(admin), _patient(admin)
    client = APIClient()
    client.force_authenticate(user=admin)
    payload = _payload(doctor, patient)

    first = client.post(
        "/api/v1/appointments/",
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="booking-attempt-001",
    )
    replay = client.post(
        "/api/v1/appointments/",
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="booking-attempt-001",
    )

    assert first.status_code == replay.status_code == 201
    assert first.data["id"] == replay.data["id"]
    assert replay["Idempotency-Replayed"] == "true"
    assert Appointment.objects.count() == 1
    assert AppointmentHistory.objects.filter(appointment_id=first.data["id"]).count() == 2
    assert (
        AuditEvent.objects.filter(action="appointments.created", object_id=first.data["id"]).count()
        == 1
    )


@pytest.mark.django_db
def test_booking_idempotency_key_rejects_a_different_payload() -> None:
    admin = User.objects.create_superuser(
        username="appointment-idempotency-conflict-admin",
        password="Strong-test-password-123",
    )
    doctor, first_patient, second_patient = (
        _doctor(admin),
        _patient(admin),
        _patient(admin),
    )
    client = APIClient()
    client.force_authenticate(user=admin)
    first = client.post(
        "/api/v1/appointments/",
        _payload(doctor, first_patient),
        format="json",
        HTTP_IDEMPOTENCY_KEY="booking-attempt-002",
    )
    conflict = client.post(
        "/api/v1/appointments/",
        _payload(doctor, second_patient),
        format="json",
        HTTP_IDEMPOTENCY_KEY="booking-attempt-002",
    )

    assert first.status_code == 201
    assert conflict.status_code == 409
    assert Appointment.objects.count() == 1


@pytest.mark.django_db
def test_booking_idempotency_key_rejects_invalid_header_values() -> None:
    admin = User.objects.create_superuser(
        username="appointment-idempotency-invalid-admin",
        password="Strong-test-password-123",
    )
    doctor, patient = _doctor(admin), _patient(admin)
    client = APIClient()
    client.force_authenticate(user=admin)

    for invalid_key in ("invalid key with spaces", " booking-attempt-003", "booking-attempt-003 "):
        response = client.post(
            "/api/v1/appointments/",
            _payload(doctor, patient),
            format="json",
            HTTP_IDEMPOTENCY_KEY=invalid_key,
        )
        assert response.status_code == 400

    assert Appointment.objects.count() == 0


@pytest.mark.django_db(transaction=True)
def test_concurrent_booking_retries_with_same_idempotency_key_create_once() -> None:
    admin = User.objects.create_superuser(
        username="appointment-idempotency-concurrency-admin",
        password="Strong-test-password-123",
    )
    doctor, patient = _doctor(admin), _patient(admin)
    barrier = Barrier(2)

    def book() -> tuple[int, str]:
        close_old_connections()
        client = APIClient()
        client.force_authenticate(user=admin)
        barrier.wait(timeout=10)
        try:
            response = client.post(
                "/api/v1/appointments/",
                _payload(doctor, patient),
                format="json",
                HTTP_IDEMPOTENCY_KEY="booking-concurrent-001",
            )
            return response.status_code, response.data.get("id", "")
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: book(), range(2)))

    assert [status_code for status_code, _ in results] == [201, 201]
    assert len({appointment_id for _, appointment_id in results}) == 1
    assert Appointment.objects.filter(idempotency_key="booking-concurrent-001").count() == 1
