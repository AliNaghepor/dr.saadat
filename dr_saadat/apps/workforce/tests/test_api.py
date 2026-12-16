"""Doctor profiles and primary-doctor assignment contract tests."""

from unittest.mock import patch
from uuid import UUID

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.patients.models import Patient, PatientDoctorHistory
from dr_saadat.apps.patients.tests.profiles import complete_creation_profile, complete_profile
from dr_saadat.apps.workforce.models import Doctor

User = get_user_model()


def _client_with_permissions(*codes: str) -> APIClient:
    user = User.objects.create_user(
        username=f"workforce-user-{User.objects.count()}",
        password="Strong-test-password-123",
    )
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(code=f"workforce_test_{User.objects.count()}", name="Workforce test")
    role.permissions.set(PermissionCode.objects.filter(code__in=codes))
    profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.mark.django_db
def test_doctor_profile_create_search_and_update() -> None:
    admin = User.objects.create_superuser(
        username="doctor-admin", password="Strong-test-password-123"
    )
    client = APIClient()
    client.force_authenticate(user=admin)

    created = client.post(
        "/api/v1/doctors/",
        {
            "first_name": "سارا",
            "last_name": "احمدی",
            "license_number": "MED-1001",
            "specialty": "ارتودنسی",
        },
        format="json",
    )
    assert created.status_code == 201
    doctor_id = created.data["id"]
    assert Doctor.objects.filter(pk=doctor_id, created_by=admin).exists()

    search = client.get("/api/v1/doctors/", {"q": "MED-1001"})
    assert search.status_code == 200
    assert [item["id"] for item in search.data["results"]] == [doctor_id]

    updated = client.patch(f"/api/v1/doctors/{doctor_id}/", {"phone": "09120000000"}, format="json")
    assert updated.status_code == 200
    assert updated.data["phone"] == "09120000000"


@pytest.mark.django_db
def test_doctor_license_number_is_unique() -> None:
    admin = User.objects.create_superuser(
        username="doctor-duplicate-admin", password="Strong-test-password-123"
    )
    client = APIClient()
    client.force_authenticate(user=admin)
    payload = {"first_name": "Ali", "last_name": "Rezaei", "license_number": "LIC-77"}
    assert client.post("/api/v1/doctors/", payload, format="json").status_code == 201
    assert (
        client.post(
            "/api/v1/doctors/", {**payload, "first_name": "Sara"}, format="json"
        ).status_code
        == 400
    )
    assert Doctor.objects.count() == 1


@pytest.mark.django_db
def test_primary_doctor_assignment_preserves_effective_dated_history() -> None:
    admin = User.objects.create_superuser(
        username="primary-doctor-admin", password="Strong-test-password-123"
    )
    client = APIClient()
    client.force_authenticate(user=admin)
    first = client.post(
        "/api/v1/doctors/",
        {"first_name": "First", "last_name": "Doctor"},
        format="json",
    )
    second = client.post(
        "/api/v1/doctors/",
        {"first_name": "Second", "last_name": "Doctor"},
        format="json",
    )
    patient_response = client.post(
        "/api/v1/patients/",
        {
            **complete_profile(),
            "alternate_identifier": "DOCTOR-PAT-1",
            "first_name": "Patient",
            "last_name": "One",
            "primary_doctor_id": first.data["id"],
        },
        format="json",
    )
    assert patient_response.status_code == 201
    patient = Patient.objects.get(pk=patient_response.data["id"])
    assert patient.primary_doctor_id == UUID(first.data["id"])
    assert (
        PatientDoctorHistory.objects.filter(
            patient=patient, doctor_id=first.data["id"], ended_at__isnull=True
        ).count()
        == 1
    )

    changed = client.patch(
        f"/api/v1/patients/{patient.pk}/",
        {"primary_doctor_id": second.data["id"]},
        format="json",
    )
    assert changed.status_code == 200
    assert changed.data["primary_doctor_id"] == second.data["id"]
    assert changed.data["primary_doctor"]["full_name"] == "Second Doctor"
    history = client.get(f"/api/v1/patients/{patient.pk}/primary-doctor-history/")
    assert history.status_code == 200
    assert len(history.data) == 2
    assert history.data[0]["doctor_id"] == second.data["id"]
    assert history.data[0]["ended_at"] is None
    assert history.data[1]["doctor_id"] == first.data["id"]
    assert history.data[1]["ended_at"] is not None

    cleared = client.patch(
        f"/api/v1/patients/{patient.pk}/", {"primary_doctor_id": None}, format="json"
    )
    # The current demographic contract rejects clearing an assigned doctor.
    assert cleared.status_code == 400
    patient.refresh_from_db()
    assert patient.primary_doctor_id == UUID(second.data["id"])
    assert PatientDoctorHistory.objects.filter(patient=patient, ended_at__isnull=True).count() == 1


@pytest.mark.django_db
def test_inactive_or_unknown_doctor_cannot_be_assigned() -> None:
    admin = User.objects.create_superuser(
        username="inactive-doctor-admin", password="Strong-test-password-123"
    )
    client = APIClient()
    client.force_authenticate(user=admin)
    created = client.post(
        "/api/v1/doctors/", {"first_name": "Inactive", "last_name": "Doctor"}, format="json"
    )
    doctor = Doctor.objects.get(pk=created.data["id"])
    doctor.is_active = False
    doctor.save(update_fields=["is_active"])
    patient = client.post(
        "/api/v1/patients/",
        {
            **complete_creation_profile(),
            "alternate_identifier": "DOCTOR-PAT-2",
            "first_name": "P",
            "last_name": "Two",
        },
        format="json",
    )
    patient_id = patient.data["id"]

    inactive = client.patch(
        f"/api/v1/patients/{patient_id}/",
        {"primary_doctor_id": str(doctor.pk)},
        format="json",
    )
    unknown = client.patch(
        f"/api/v1/patients/{patient_id}/",
        {"primary_doctor_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"},
        format="json",
    )
    assert inactive.status_code == 400
    assert unknown.status_code == 400
    assert PatientDoctorHistory.objects.filter(patient_id=patient_id).count() == 1


@pytest.mark.django_db
def test_primary_doctor_assignment_requires_its_own_permission() -> None:
    admin = User.objects.create_superuser(
        username="assign-doctor-admin", password="Strong-test-password-123"
    )
    doctor = Doctor.objects.create(
        first_name="Allowed", last_name="Doctor", created_by=admin, updated_by=admin
    )
    patient = Patient.objects.create(
        file_number="00000001",
        alternate_identifier="NO-ASSIGN-PAT",
        first_name="Patient",
        last_name="NoPermission",
        created_by=admin,
        updated_by=admin,
    )
    client = _client_with_permissions("patients.read", "patients.update")
    response = client.patch(
        f"/api/v1/patients/{patient.pk}/",
        {"primary_doctor_id": str(doctor.pk)},
        format="json",
    )
    assert response.status_code == 403
    patient.refresh_from_db()
    assert patient.primary_doctor_id is None
    assert PatientDoctorHistory.objects.filter(patient=patient).count() == 0


@pytest.mark.django_db
def test_doctor_management_requires_workforce_permission() -> None:
    client = _client_with_permissions("patients.read")
    response = client.post(
        "/api/v1/doctors/",
        {"first_name": "Forbidden", "last_name": "Doctor"},
        format="json",
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_doctor_directory_requires_doctors_read_permission() -> None:
    client = _client_with_permissions("patients.read")
    assert client.get("/api/v1/doctors/").status_code == 403

    reader = _client_with_permissions("doctors.read")
    assert reader.get("/api/v1/doctors/").status_code == 200
    assert (
        reader.post(
            "/api/v1/doctors/",
            {"first_name": "Read", "last_name": "Only"},
            format="json",
        ).status_code
        == 403
    )


@pytest.mark.django_db
def test_patient_creation_rolls_back_if_doctor_deactivates_before_assignment_commit() -> None:
    admin = User.objects.create_superuser(
        username="doctor-race-admin", password="Strong-test-password-123"
    )
    client = APIClient()
    client.force_authenticate(user=admin)
    doctor = client.post(
        "/api/v1/doctors/",
        {"first_name": "Race", "last_name": "Doctor"},
        format="json",
    )
    with patch(
        "dr_saadat.apps.patients.application.primary_doctor.lock_active_doctor",
        return_value=False,
    ):
        response = client.post(
            "/api/v1/patients/",
            {
                **complete_profile(),
                "alternate_identifier": "DOCTOR-RACE-PAT",
                "first_name": "Race",
                "last_name": "Patient",
                "primary_doctor_id": doctor.data["id"],
            },
            format="json",
        )
    assert response.status_code == 400
    assert not Patient.objects.filter(alternate_identifier="DOCTOR-RACE-PAT").exists()
    assert PatientDoctorHistory.objects.count() == 0


@pytest.mark.django_db
def test_patient_creation_allows_first_assignment_without_reassignment_permission() -> None:
    admin = User.objects.create_superuser(
        username="doctor-create-permission-admin",
        password="Strong-test-password-123",
    )
    doctor = Doctor.objects.create(
        first_name="Assigned", last_name="Doctor", created_by=admin, updated_by=admin
    )
    client = _client_with_permissions("patients.create", "doctors.read")
    response = client.post(
        "/api/v1/patients/",
        {
            **complete_profile(),
            "alternate_identifier": "NO-ASSIGN-CREATE",
            "first_name": "Patient",
            "last_name": "NoPermission",
            "primary_doctor_id": str(doctor.pk),
        },
        format="json",
    )
    assert response.status_code == 201
    assert (
        Patient.objects.get(alternate_identifier="NO-ASSIGN-CREATE").primary_doctor_id == doctor.pk
    )


@pytest.mark.django_db
def test_doctor_write_rejects_server_managed_fields() -> None:
    admin = User.objects.create_superuser(
        username="doctor-overpost-admin", password="Strong-test-password-123"
    )
    client = APIClient()
    client.force_authenticate(user=admin)

    created = client.post(
        "/api/v1/doctors/",
        {
            "first_name": "Overpost",
            "last_name": "Doctor",
            "created_by": admin.pk,
            "updated_by": admin.pk,
        },
        format="json",
    )
    assert created.status_code == 400
    assert not Doctor.objects.filter(first_name="Overpost").exists()

    doctor = Doctor.objects.create(
        first_name="Existing",
        last_name="Doctor",
        created_by=admin,
        updated_by=admin,
    )
    updated = client.patch(
        f"/api/v1/doctors/{doctor.pk}/",
        {"created_at": "2099-01-01T00:00:00Z"},
        format="json",
    )
    assert updated.status_code == 400
    doctor.refresh_from_db()
    assert doctor.first_name == "Existing"
