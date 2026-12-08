"""Object-level appointment permission boundary tests."""

from typing import Any

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from dr_saadat.apps.appointments.models import Appointment, DoctorWeeklySchedule
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.workforce.models import Doctor

User = get_user_model()


def _client_with_permissions(*codes: str) -> APIClient:
    user = User.objects.create_user(
        username=f"appointment-object-user-{User.objects.count()}",
        password="Strong-test-password-123",
    )
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(
        code=f"appointment_object_test_{User.objects.count()}",
        name="Appointment object test",
    )
    role.permissions.set(PermissionCode.objects.filter(code__in=codes))
    profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _doctor(actor: Any) -> Doctor:
    doctor = Doctor.objects.create(
        first_name="Sara",
        last_name="ObjectBoundary",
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


@pytest.mark.django_db
def test_appointment_object_read_and_update_permissions_are_independent() -> None:
    admin = User.objects.create_superuser(
        username="appointment-object-boundary-admin",
        password="Strong-test-password-123",
    )
    doctor = _doctor(admin)
    patient = Patient.objects.create(
        file_number="00000001",
        alternate_identifier="APT-OBJECT-BOUNDARY-1",
        first_name="Ali",
        last_name="Patient",
        created_by=admin,
        updated_by=admin,
    )
    creator = APIClient()
    creator.force_authenticate(user=admin)
    created = creator.post(
        "/api/v1/appointments/",
        {
            "patient_id": str(patient.pk),
            "doctor_id": str(doctor.pk),
            "appointment_date": "2027-01-15",
            "start_time": "09:00:00",
            "duration_minutes": 30,
        },
        format="json",
    )
    assert created.status_code == 201
    appointment_id = created.data["id"]

    updater_without_read = _client_with_permissions("appointments.update")
    read_attempt = updater_without_read.get(f"/api/v1/appointments/{appointment_id}/")
    assert read_attempt.status_code == 403

    reader_without_update = _client_with_permissions("appointments.read")
    update_attempt = reader_without_update.patch(
        f"/api/v1/appointments/{appointment_id}/",
        {"followup_status": Appointment.FollowupStatus.CONFIRMED},
        format="json",
    )
    assert update_attempt.status_code == 403

    appointment = Appointment.objects.get(pk=appointment_id)
    assert appointment.followup_status == Appointment.FollowupStatus.NOT_CONTACTED
