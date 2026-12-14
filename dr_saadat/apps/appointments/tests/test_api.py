"""Appointment API regression tests."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, time, timedelta
from threading import Barrier
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.db import close_old_connections
from django.utils import timezone
from rest_framework.test import APIClient

from dr_saadat.apps.appointments.application.commands import create_appointment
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
    # Accounts without a full name must still identify the original booking user.
    assert response.data["created_by_name"] == admin.get_username()
    assert response.data["followup_by_name"] is None
    detail = f"/api/v1/appointments/{appointment.pk}/"
    assert client.get(detail).data["created_by_name"] == admin.get_username()
    daily = client.get("/api/v1/appointments/?date=2027-01-15")
    assert daily.status_code == 200
    assert daily.data["results"][0]["created_by_name"] == admin.get_username()
    assert daily.data["results"][0]["followup_by_name"] is None
    assert appointment.patient_id == patient.pk
    assert response.data["doctor"]["id"] == str(doctor.pk)
    assert appointment.history.count() == 2
    event = AuditEvent.objects.get(action="appointments.created", object_id=str(appointment.pk))
    audit_data = event.after_data if isinstance(event.after_data, dict) else {}
    assert "patient_id" in audit_data
    assert "temporary_patient_info" not in audit_data


@pytest.mark.django_db
def test_daily_list_has_permission_gated_contacts_and_actual_followup_actor() -> None:
    creator = User.objects.create_superuser(
        username="desk-creator",
        first_name="Booking",
        last_name="Clerk",
        password="Strong-test-password-123",
    )
    followup = User.objects.create_superuser(
        username="desk-followup",
        first_name="Calling",
        last_name="Clerk",
        password="Strong-test-password-123",
    )
    doctor, patient = _doctor(creator), _patient(creator)
    patient.mobile, patient.landline = "09120000000", "02100000000"
    patient.save(update_fields=["mobile", "landline"])
    client = APIClient()
    client.force_authenticate(user=creator)
    response = client.post(
        "/api/v1/appointments/",
        _payload(doctor, patient, followup_status="contacted"),
        format="json",
    )
    assert response.status_code == 201
    assert response.data["followup_by_name"] == "Booking Clerk"
    assert response.data["followup_status"] == "contacted"
    detail = f"/api/v1/appointments/{response.data['id']}/"
    client.force_authenticate(user=followup)
    update = client.patch(detail, {"followup_status": "no_answer"}, format="json")
    assert update.status_code == 200
    assert update.data["followup_by_name"] == "Calling Clerk"
    assert update.data["created_by_name"] == "Booking Clerk"
    client.force_authenticate(user=creator)
    assert client.patch(detail, {"reason": "Checkup"}, format="json").status_code == 200
    assert client.patch(detail, {"followup_note": "Note only"}, format="json").status_code == 200
    daily = "/api/v1/appointments/?date=2027-01-15"
    listed = client.get(daily).data["results"][0]
    assert listed["patient"] == {
        "file_number": patient.file_number,
        "full_name": "Ali Patient",
        "mobile": patient.mobile,
        "landline": patient.landline,
        "national_id": patient.national_id,
        "alternate_identifier": patient.alternate_identifier,
    }
    assert listed["created_by_name"] == "Booking Clerk"
    assert listed["followup_by_name"] == "Calling Clerk"

    unnamed_operator = User.objects.create_superuser(
        username="desk-unnamed", password="Strong-test-password-123"
    )
    client.force_authenticate(user=unnamed_operator)
    update = client.patch(detail, {"followup_status": "confirmed"}, format="json")
    assert update.status_code == 200
    assert update.data["followup_by_name"] == "desk-unnamed"
    assert update.data["created_by_name"] == "Booking Clerk"
    client.force_authenticate(user=creator)
    assert client.patch(detail, {"reason": "Updated reason"}, format="json").status_code == 200
    assert client.get(detail).data["followup_by_name"] == "desk-unnamed"
    assert client.get(daily).data["results"][0]["followup_by_name"] == "desk-unnamed"
    without_patient_read = _client_with_permissions("appointments.read")
    assert without_patient_read.get(daily).data["results"][0]["patient"] is None


@pytest.mark.django_db
def test_temporary_patient_can_be_booked_without_creating_patient_record() -> None:
    admin = User.objects.create_superuser(
        username="temporary-appointment-admin", password="Strong-test-password-123"
    )
    doctor = _doctor(admin)
    client = APIClient()
    client.force_authenticate(user=admin)
    endpoint = "/api/v1/appointments/"
    base = {
        "doctor_id": str(doctor.pk),
        "appointment_date": "2027-01-15",
        "start_time": "09:00",
    }
    visitor = {"first_name": "Test", "last_name": "Visitor"}
    for fields in (
        {},
        {"national_id": "1111111111"},
        {
            "national_id": "0012345679",
            "alternate_identifier": "TEST-FOREIGN-ID",
        },
    ):
        rejected = client.post(
            endpoint, {**base, "temporary_patient_info": {**visitor, **fields}}, format="json"
        )
        assert rejected.status_code == 400
    assert not Appointment.objects.exists()
    response = client.post(
        "/api/v1/appointments/",
        {
            "doctor_id": str(doctor.pk),
            "appointment_date": "2027-01-15",
            "start_time": "10:00:00",
            "temporary_patient_info": {
                "first_name": "Temporary",
                "national_id": "۰۰۱۲۳۴۵۶۷۹",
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
    assert appointment.temporary_patient_info["national_id"] == "0012345679"
    assert response.data["temporary_patient_info"]["national_id"] == "0012345679"
    restricted = _client_with_permissions("appointments.read")
    restricted_details = restricted.get(f"/api/v1/appointments/{appointment.pk}/").data
    assert "national_id" not in restricted_details["temporary_patient_info"]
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
def test_cancellation_reason_is_validated_and_preserved_on_retry() -> None:
    admin = User.objects.create_superuser(
        username="appointment-cancel-reason-admin", password="Strong-test-password-123"
    )
    doctor, patient = _doctor(admin), _patient(admin)
    client = APIClient()
    client.force_authenticate(user=admin)
    created = client.post("/api/v1/appointments/", _payload(doctor, patient), format="json")
    assert created.status_code == 201
    url = f"/api/v1/appointments/{created.data['id']}/"

    for invalid_reason in ("   ", "a" * 251):
        invalid = client.post(f"{url}cancel/", {"reason": invalid_reason}, format="json")
        assert invalid.status_code == 400
    assert client.get(url).data["status"] == Appointment.Status.SCHEDULED

    cancelled = client.post(f"{url}cancel/", {"reason": " درخواست بیمار "}, format="json")
    assert cancelled.status_code == 200
    assert cancelled.data["status"] == Appointment.Status.CANCELLED
    assert cancelled.data["reason"] == created.data["reason"]

    retry = client.post(f"{url}cancel/", {"reason": "Other reason"}, format="json")
    assert retry.status_code == 200
    history = client.get(f"{url}history/")
    assert history.status_code == 200
    cancellation_events = [
        event for event in history.data if event["new_value"] == Appointment.Status.CANCELLED
    ]
    assert [event["note"] for event in cancellation_events] == ["درخواست بیمار"]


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
            "temporary_patient_info": {
                "first_name": "Walk",
                "last_name": "In",
                "alternate_identifier": "TEST-FOREIGN-ID",
            },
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
def test_appointment_booking_rolls_back_sequence_and_record_when_history_write_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    admin = User.objects.create_superuser(
        username="appointment-rollback-admin",
        password="Strong-test-password-123",
    )
    doctor, patient = _doctor(admin), _patient(admin)
    values = _payload(doctor, patient)
    values["doctor_id"] = doctor.pk
    values["patient_id"] = patient.pk
    values["appointment_date"] = date.fromisoformat(values["appointment_date"])
    values["start_time"] = time.fromisoformat(values["start_time"])
    AppointmentNumberSequence.objects.update_or_create(pk=1, defaults={"next_value": 41})
    history_manager = AppointmentHistory.objects

    def fail_history_write(*args: object, **kwargs: object) -> None:
        raise RuntimeError("injected failure while writing appointment history")

    monkeypatch.setattr(history_manager, "bulk_create", fail_history_write)

    with pytest.raises(RuntimeError, match="injected failure"):
        create_appointment(actor=admin, values=values)

    assert Appointment.objects.count() == 0
    assert AppointmentHistory.objects.count() == 0
    assert list(AppointmentNumberSequence.objects.values_list("pk", "next_value")) == [(1, 41)]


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
def test_booking_works_without_doctor_hours_and_cannot_overlap() -> None:
    admin = User.objects.create_superuser(
        username="booking-without-hours", password="Strong-test-password-123"
    )
    doctor, patient = _doctor(admin), _patient(admin)
    DoctorWeeklySchedule.objects.filter(doctor_id=doctor.pk).delete()
    client = APIClient()
    client.force_authenticate(user=admin)

    booked = client.post("/api/v1/appointments/", _payload(doctor, patient), format="json")
    assert booked.status_code == 201
    overlap = client.post(
        "/api/v1/appointments/",
        _payload(doctor, _patient(admin), start_time="09:15:00"),
        format="json",
    )
    assert overlap.status_code == 409
    assert overlap.data["error"]["details"][0]["code"] == "appointment_doctor_slot_taken"
    assert Appointment.objects.count() == 1


@pytest.mark.django_db
def test_retired_doctor_hours_do_not_block_booking_rescheduling_or_linking() -> None:
    admin = User.objects.create_superuser(
        username="retired-doctor-hours", password="Strong-test-password-123"
    )
    doctor, patient = _doctor(admin), _patient(admin)
    DoctorWeeklySchedule.objects.filter(doctor_id=doctor.pk, weekday=4).update(
        start_time="08:00", end_time="17:00", break_start="12:00", break_end="13:00"
    )
    DoctorWeeklySchedule.objects.filter(doctor_id=doctor.pk, weekday=5).update(
        is_working=False, start_time=None, end_time=None
    )
    exception = DoctorScheduleException.objects.create(
        doctor_id=doctor.pk,
        exception_date="2027-01-16",
        is_working=False,
        created_by=admin,
        updated_by=admin,
    )
    client = APIClient()
    client.force_authenticate(user=admin)

    booked = client.post(
        "/api/v1/appointments/", _payload(doctor, patient, start_time="12:15:00"), format="json"
    )
    assert booked.status_code == 201
    moved = client.post(
        f"/api/v1/appointments/{booked.data['id']}/reschedule/",
        {"appointment_date": "2027-01-16", "start_time": "12:15:00"},
        format="json",
    )
    assert moved.status_code == 201
    assert moved.data["replacement"]["appointment_date"] == "2027-01-16"

    prospect = client.post(
        "/api/v1/appointments/",
        {
            "temporary_patient_info": {
                "first_name": "New",
                "last_name": "Visitor",
                "alternate_identifier": "TEST-FOREIGN-ID",
            },
            "doctor_id": str(doctor.pk),
            "appointment_date": "2027-01-16",
            "start_time": "17:45:00",
        },
        format="json",
    )
    assert prospect.status_code == 201
    linked_patient = _patient(admin)
    linked = client.post(
        f"/api/v1/appointments/{prospect.data['id']}/link-patient/",
        {"patient_id": str(linked_patient.pk)},
        format="json",
    )
    assert linked.status_code == 200
    assert str(linked.data["patient_id"]) == str(linked_patient.pk)

    weekly = f"/api/v1/appointments/schedules/{doctor.pk}/"
    assert client.get(weekly).status_code == 404
    assert client.put(weekly, {"days": []}, format="json").status_code == 404
    assert client.get(weekly + "exceptions/").status_code == 404
    assert client.post(weekly + "exceptions/", {}, format="json").status_code == 404
    assert client.delete(weekly + f"exceptions/{exception.pk}/").status_code == 404
    assert DoctorWeeklySchedule.objects.filter(doctor_id=doctor.pk).count() == 7
    assert DoctorScheduleException.objects.filter(pk=exception.pk).exists()


@pytest.mark.django_db
def test_scheduling_policy_controls_default_duration_and_retires_hours_override() -> None:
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
    assert "allow_outside_working_hours" not in policy.data
    legacy = client.patch(
        "/api/v1/appointments/scheduling-policy/",
        {"allow_outside_working_hours": True},
        format="json",
    )
    assert legacy.status_code == 400
    payload = _payload(doctor, patient, start_time="10:00:00")
    payload.pop("duration_minutes")
    created = client.post("/api/v1/appointments/", payload, format="json")
    assert created.status_code == 201
    assert created.data["duration_minutes"] == 45
    assert AppointmentSchedulingPolicy.objects.get(pk=1).default_duration_minutes == 45


@pytest.mark.django_db
def test_month_counts_use_selected_doctor_and_existing_reception_scope() -> None:
    manager = User.objects.create_superuser(
        username="counts-manager", password="Strong-test-password-123"
    )
    doctor, other, patient = _doctor(manager), _doctor(manager), _patient(manager)
    today = timezone.localdate()
    yesterday, tomorrow = today - timedelta(days=1), today + timedelta(days=1)
    fixtures = [
        (doctor, yesterday, Appointment.Status.SCHEDULED),
        (doctor, today, Appointment.Status.SCHEDULED),
        (doctor, today, Appointment.Status.ATTENDED),
        (doctor, today, Appointment.Status.CANCELLED),
        (doctor, today, Appointment.Status.RESCHEDULED),
        (doctor, tomorrow, Appointment.Status.SCHEDULED),
        (other, today, Appointment.Status.CONFIRMED),
    ]
    Appointment.objects.bulk_create(
        [
            Appointment(
                appointment_number=f"{index:010d}",
                doctor_id=d.pk,
                patient_id=patient.pk,
                appointment_date=day,
                start_time=f"12:{index:02d}",
                status=state,
                created_by=manager,
                updated_by=manager,
            )
            for index, (d, day, state) in enumerate(fixtures, 1)
        ]
    )
    url = "/api/v1/appointments/calendar-counts/"
    query = {"doctor_id": str(doctor.pk), "from_date": yesterday, "through_date": today}
    admin = APIClient()
    admin.force_authenticate(manager)
    response = admin.get(url, {key: str(value) for key, value in (query).items()})
    assert response.status_code == 200 and response.json() == {
        "results": [
            {"date": yesterday.isoformat(), "count": 1},
            {"date": today.isoformat(), "count": 2},
        ]
    }
    reader = _client_with_permissions("appointments.read")
    reception, _ = Role.objects.get_or_create(code="receptionist", defaults={"name": "Reception"})
    IdentityProfile.objects.get(user__username__startswith="appointment-user-").roles.add(reception)
    assert reader.get(url, {key: str(value) for key, value in (query).items()}).json() == {
        "results": [{"date": today.isoformat(), "count": 2}]
    }
    assert (
        _client_with_permissions("patients.read")
        .get(url, {key: str(value) for key, value in (query).items()})
        .status_code
        == 403
    )
    for invalid in (
        {"doctor_id": ""},
        {"from_date": "2026-02-31"},
        {"through_date": yesterday - timedelta(days=1)},
        {"through_date": yesterday + timedelta(days=31)},
    ):
        assert (
            admin.get(
                url, {key: str(value) for key, value in ({**query, **invalid}).items()}
            ).status_code
            == 400
        )
