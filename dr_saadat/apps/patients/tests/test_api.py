"""Patient identity, search, pagination, audit and medical privacy tests."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection, connections
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.test import APIClient

from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.patients.application.patient_numbers import create_patient
from dr_saadat.apps.patients.models import (
    Patient,
    PatientAllergy,
    PatientNumberSequence,
    PatientOption,
)
from dr_saadat.apps.patients.tests.profiles import complete_creation_profile as _creation_profile
from dr_saadat.apps.patients.tests.profiles import complete_profile as _complete_profile
from dr_saadat.apps.workforce.models import Doctor

User = get_user_model()


def _client_with_permissions(*codes: str, role_code: str | None = None) -> APIClient:
    user = User.objects.create_user(
        username=f"user-{User.objects.count()}",
        password="Strong-test-password-123",
    )
    profile = IdentityProfile.objects.create(user=user)
    role, _ = Role.objects.get_or_create(
        code=role_code or f"test_role_{User.objects.count()}", defaults={"name": "Test role"}
    )
    permissions = PermissionCode.objects.filter(code__in=codes)
    role.permissions.set(permissions)
    profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.mark.django_db
def test_patient_create_generates_separate_uuid_and_file_number() -> None:
    client = APIClient()
    user = User.objects.create_superuser(
        username="patient-admin", password="Strong-test-password-123"
    )
    client.force_authenticate(user=user)

    response = client.post(
        "/api/v1/patients/",
        {
            **_creation_profile(),
            "national_id": "۰۰۱۲۳۴۵۶۷۹",
            "first_name": "علی",
            "last_name": "رضایی",
            "mobile": "۰۹۱۲۰۰۰۰۰۰۰",
            "birth_date_jalali": "۱۴۰۲/۰۱/۰۱",
        },
        format="json",
    )

    assert response.status_code == 201
    patient = Patient.objects.get(pk=response.data["id"])
    assert patient.file_number == "1"
    assert str(patient.pk) != patient.file_number
    assert patient.national_id == "0012345679"
    assert patient.mobile == "09120000000"
    assert patient.birth_date is not None
    assert patient.birth_date.isoformat() == "2023-03-21"
    assert patient.birth_date_jalali == "1402/01/01"
    assert "has_opg" not in response.data
    detail = client.get(f"/api/v1/patients/{patient.pk}/")
    assert detail.status_code == 200
    assert "has_opg" not in detail.data

    second = client.post(
        "/api/v1/patients/",
        {
            **_creation_profile(),
            "alternate_identifier": "ALT-0002",
            "first_name": "سارا",
            "last_name": "احمدی",
        },
        format="json",
    )
    assert second.status_code == 201
    assert second.data["file_number"] == "2"


@pytest.mark.django_db
def test_patient_requires_exactly_one_national_or_alternate_identifier() -> None:
    client = APIClient()
    user = User.objects.create_superuser(
        username="patient-admin-2", password="Strong-test-password-123"
    )
    client.force_authenticate(user=user)

    response = client.post(
        "/api/v1/patients/",
        {**_creation_profile(), "first_name": "مریم", "last_name": "محمدی"},
        format="json",
    )

    assert response.status_code == 400
    assert "alternate_identifier" in response.data["error"]["details"][0]["field"]


@pytest.mark.django_db
def test_invalid_national_id_checksum_is_rejected() -> None:
    client = APIClient()
    user = User.objects.create_superuser(
        username="patient-invalid-id-admin", password="Strong-test-password-123"
    )
    client.force_authenticate(user=user)

    response = client.post(
        "/api/v1/patients/",
        {
            **_creation_profile(),
            "national_id": "0012345678",
            "first_name": "Test",
            "last_name": "Patient",
        },
        format="json",
    )

    assert response.status_code == 400
    assert response.data["error"]["details"][0]["field"] == "national_id"


@pytest.mark.django_db
def test_patient_without_national_id_can_use_unique_alternate_identifier() -> None:
    client = APIClient()
    user = User.objects.create_superuser(
        username="patient-admin-3", password="Strong-test-password-123"
    )
    client.force_authenticate(user=user)

    response = client.post(
        "/api/v1/patients/",
        {
            **_creation_profile(),
            "alternate_identifier": "FOREIGN-123",
            "first_name": "Sara",
            "last_name": "Smith",
            "mobile": "+49 151 12345678",
        },
        format="json",
    )

    assert response.status_code == 201
    patient = Patient.objects.get(pk=response.data["id"])
    assert patient.alternate_identifier == "FOREIGN-123"
    assert patient.national_id == ""
    assert patient.mobile == "+4915112345678"


@pytest.mark.django_db
def test_duplicate_alternate_identifier_is_rejected() -> None:
    client = APIClient()
    user = User.objects.create_superuser(
        username="patient-duplicate-alternate-admin",
        password="Strong-test-password-123",
    )
    client.force_authenticate(user=user)
    payload = {
        **_creation_profile(),
        "alternate_identifier": "PASSPORT-FOREIGN-123",
        "first_name": "Sara",
        "last_name": "Smith",
    }

    assert client.post("/api/v1/patients/", payload, format="json").status_code == 201
    duplicate = client.post(
        "/api/v1/patients/",
        {**payload, "first_name": "Another"},
        format="json",
    )

    assert duplicate.status_code == 400
    assert duplicate.data["error"]["details"][0]["field"] == "alternate_identifier"
    assert Patient.objects.filter(alternate_identifier="PASSPORT-FOREIGN-123").count() == 1


@pytest.mark.django_db
def test_duplicate_national_id_is_rejected() -> None:
    client = APIClient()
    user = User.objects.create_superuser(
        username="patient-admin-4", password="Strong-test-password-123"
    )
    client.force_authenticate(user=user)
    payload = {
        **_creation_profile(),
        "national_id": "0012345679",
        "first_name": "Ali",
        "last_name": "Rezaei",
    }
    assert client.post("/api/v1/patients/", payload, format="json").status_code == 201
    duplicate = client.post(
        "/api/v1/patients/",
        {**payload, "first_name": "Another"},
        format="json",
    )
    assert duplicate.status_code == 400


@pytest.mark.django_db
def test_patient_search_normalizes_persian_letters_and_digits() -> None:
    admin = User.objects.create_superuser(
        username="patient-search-admin", password="Strong-test-password-123"
    )
    patient = Patient.objects.create(
        file_number="00000001",
        national_id="0012345671",
        first_name="کیان",
        last_name="محمدی",
        created_by=admin,
        updated_by=admin,
    )
    client = APIClient()
    client.force_authenticate(user=admin)

    response = client.get("/api/v1/patients/", {"q": "كيان ۰۰۱۲۳۴۵۶۷۱"})

    assert response.status_code == 200
    assert [item["id"] for item in response.data["results"]] == [str(patient.pk)]


@pytest.mark.django_db
def test_patient_list_caps_page_size_at_fifty() -> None:
    admin = User.objects.create_superuser(
        username="patient-page-admin", password="Strong-test-password-123"
    )
    for index in range(55):
        Patient.objects.create(
            file_number=f"{index + 1:08d}",
            national_id=f"{index + 1000000000:010d}",
            first_name="Test",
            last_name=f"Patient {index}",
            created_by=admin,
            updated_by=admin,
        )
    client = APIClient()
    client.force_authenticate(user=admin)

    response = client.get("/api/v1/patients/", {"page_size": 500})

    assert response.status_code == 200
    assert len(response.data["results"]) == 50
    assert response.data["count"] == 55


@pytest.mark.django_db
def test_medical_records_are_not_available_without_confidential_permission() -> None:
    admin = User.objects.create_superuser(
        username="patient-medical-admin", password="Strong-test-password-123"
    )
    patient = Patient.objects.create(
        file_number="00000001",
        national_id="0012345671",
        first_name="Test",
        last_name="Patient",
        created_by=admin,
        updated_by=admin,
    )
    PatientAllergy.objects.create(
        patient=patient,
        created_by=admin,
        substance="Penicillin",
        reaction="Rash",
        severity="moderate",
    )
    client = _client_with_permissions("patients.read")

    response = client.get(f"/api/v1/patients/{patient.pk}/medical/")

    assert response.status_code == 403


@pytest.mark.django_db
def test_medical_update_preserves_history_and_requires_confidential_permission() -> None:
    admin = User.objects.create_superuser(
        username="patient-medical-admin-2", password="Strong-test-password-123"
    )
    patient = Patient.objects.create(
        file_number="00000001",
        national_id="0012345671",
        first_name="Test",
        last_name="Patient",
        created_by=admin,
        updated_by=admin,
    )
    client = APIClient()
    client.force_authenticate(user=admin)

    response = client.put(
        f"/api/v1/patients/{patient.pk}/medical/",
        {
            "has_opg": True,
            "allergies": [{"substance": "Penicillin", "reaction": "Rash", "severity": "moderate"}],
            "conditions": [{"name": "Hypertension"}],
            "medications": [{"name": "Drug A", "dose": "10 mg", "frequency": "Daily"}],
        },
        format="json",
        HTTP_X_DR_PATIENT_VERSION=patient.updated_at.isoformat(),
    )

    assert response.status_code == 200
    assert response.data["has_opg"] is True
    assert len(response.data["allergies"]) == 1
    assert PatientAllergy.objects.filter(patient=patient, is_active=True).count() == 1

    second = client.put(
        f"/api/v1/patients/{patient.pk}/medical/",
        {"allergies": [{"substance": "Latex", "severity": "mild"}]},
        format="json",
        HTTP_X_DR_PATIENT_VERSION=response.data["version"],
    )

    assert second.status_code == 200
    assert PatientAllergy.objects.filter(patient=patient).count() == 2
    assert PatientAllergy.objects.filter(patient=patient, is_active=True).count() == 1


@pytest.mark.django_db
def test_patient_medical_write_requires_confidential_permission() -> None:
    admin = User.objects.create_superuser(
        username="patient-medical-write-admin", password="Strong-test-password-123"
    )
    patient = Patient.objects.create(
        file_number="00000001",
        national_id="0012345671",
        first_name="Test",
        last_name="Patient",
        created_by=admin,
        updated_by=admin,
    )
    client = _client_with_permissions("patients.update")

    response = client.put(
        f"/api/v1/patients/{patient.pk}/medical/",
        {"allergies": [{"substance": "Penicillin"}]},
        format="json",
    )

    assert response.status_code == 403
    assert PatientAllergy.objects.filter(patient=patient).count() == 0


@pytest.mark.django_db
def test_patient_options_can_be_created_updated_and_deactivated() -> None:
    admin = User.objects.create_superuser(
        username="patient-options-admin", password="Strong-test-password-123"
    )
    client = APIClient()
    client.force_authenticate(user=admin)

    created = client.post(
        "/api/v1/patients/options/",
        {"category": "occupation", "value": "dentist", "label": "دندان‌پزشک"},
        format="json",
    )
    assert created.status_code == 201

    updated = client.patch(
        f"/api/v1/patients/options/{created.data['id']}/",
        {"label": "دندان‌پزشک متخصص", "is_active": False},
        format="json",
    )
    assert updated.status_code == 200
    assert updated.data["is_active"] is False
    assert client.get("/api/v1/patients/options/").data == []


@pytest.mark.django_db
def test_anonymous_patient_api_request_is_rejected() -> None:
    assert APIClient().get("/api/v1/patients/").status_code == 401


@pytest.mark.django_db
@pytest.mark.parametrize(
    "birth_date",
    ["1402/13/01", "1402/01/32", "1402/12/30", "1402-1-01"],
)
def test_invalid_jalali_birth_date_is_rejected(birth_date: str) -> None:
    admin = User.objects.create_superuser(
        username="patient-invalid-date-admin",
        password="Strong-test-password-123",
    )
    client = APIClient()
    client.force_authenticate(user=admin)

    response = client.post(
        "/api/v1/patients/",
        {
            **_creation_profile(),
            "alternate_identifier": "INVALID-DATE-1",
            "first_name": "Test",
            "last_name": "Patient",
            "birth_date_jalali": birth_date,
        },
        format="json",
    )

    assert response.status_code == 400
    assert "birth_date_jalali" in response.data["error"]["details"][0]["field"]


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(
    connection.vendor != "postgresql",
    reason="Row-lock concurrency guarantees are verified on PostgreSQL.",
)
def test_concurrent_patient_creation_allocates_unique_file_numbers() -> None:
    admin = User.objects.create_user(
        username="patient-concurrency-admin",
        password="Strong-test-password-123",
    )
    barrier = Barrier(2)

    def create_one(index: int) -> str:
        close_old_connections()
        try:
            actor = User.objects.get(pk=admin.pk)
            barrier.wait(timeout=10)
            patient = create_patient(
                actor=actor,
                values={
                    "alternate_identifier": f"CONCURRENT-{index}",
                    "first_name": "Concurrent",
                    "last_name": "Patient",
                },
            )
            return patient.file_number
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as executor:
        file_numbers = list(executor.map(create_one, (1, 2)))

    assert sorted(file_numbers) == ["1", "2"]
    assert Patient.objects.filter(file_number__in=file_numbers).count() == 2


@pytest.mark.django_db
def test_patient_write_rejects_server_managed_and_unknown_fields() -> None:
    admin = User.objects.create_superuser(
        username="patient-overpost-admin", password="Strong-test-password-123"
    )
    client = APIClient()
    client.force_authenticate(user=admin)

    created = client.post(
        "/api/v1/patients/",
        {
            "alternate_identifier": "OVERPOST-PAT-1",
            "first_name": "Test",
            "last_name": "Patient",
            "file_number": "99999999",
            "is_archived": True,
            "created_by": admin.pk,
        },
        format="json",
    )
    assert created.status_code == 400
    assert not Patient.objects.filter(alternate_identifier="OVERPOST-PAT-1").exists()

    patient = Patient.objects.create(
        file_number="00000001",
        alternate_identifier="OVERPOST-PAT-2",
        first_name="Existing",
        last_name="Patient",
        created_by=admin,
        updated_by=admin,
    )
    updated = client.patch(
        f"/api/v1/patients/{patient.pk}/",
        {"is_archived": True, "updated_by": admin.pk},
        format="json",
    )
    assert updated.status_code == 400
    patient.refresh_from_db()
    assert not hasattr(patient, "is_archived")


@pytest.mark.django_db
def test_medical_write_rejects_unknown_top_level_and_nested_fields() -> None:
    admin = User.objects.create_superuser(
        username="patient-medical-overpost-admin", password="Strong-test-password-123"
    )
    patient = Patient.objects.create(
        file_number="00000001",
        alternate_identifier="MED-OVERPOST-1",
        first_name="Test",
        last_name="Patient",
        created_by=admin,
        updated_by=admin,
    )
    client = APIClient()
    client.force_authenticate(user=admin)

    top_level = client.put(
        f"/api/v1/patients/{patient.pk}/medical/",
        {"is_archived": True},
        format="json",
    )
    nested = client.put(
        f"/api/v1/patients/{patient.pk}/medical/",
        {"allergies": [{"substance": "Penicillin", "is_active": False}]},
        format="json",
    )

    assert top_level.status_code == 400
    assert nested.status_code == 400
    assert PatientAllergy.objects.filter(patient=patient).count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("method", "suffix", "payload"),
    [
        ("get", "", None),
        ("patch", "", {"first_name": "Updated patient"}),
        ("get", "medical/", None),
        ("put", "medical/", {"has_opg": True}),
        ("get", "organization-history/", None),
        ("get", "primary-doctor-history/", None),
    ],
)
def test_patient_records_are_not_hidden_by_archive_state(
    method: str, suffix: str, payload: dict[str, object] | None
) -> None:
    admin = User.objects.create_superuser(
        username="patient-visibility-owner", password="Strong-test-password-123"
    )
    patient = Patient.objects.create(
        file_number="00000001",
        alternate_identifier="PATIENT-VISIBILITY-1",
        first_name="Visible",
        last_name="Patient",
        created_by=admin,
        updated_by=admin,
    )
    client = _client_with_permissions(
        "patients.read",
        "patients.update",
        "clinical.confidential.read",
        "doctors.read",
        "organizations.read",
    )

    if method == "patch" and payload:
        payload = {**_complete_profile(), **payload}
    url = f"/api/v1/patients/{patient.pk}/{suffix}"
    if method == "get":
        response = client.get(url)
    else:
        # Obtain the current version using the same read contract as the UI.
        current = client.get(url)
        assert current.status_code == 200, current.data
        version = current.data["version" if suffix == "medical/" else "updated_at"]
        response = getattr(client, method)(
            url,
            payload,
            format="json",
            HTTP_X_DR_PATIENT_VERSION=version,
        )

    assert response.status_code == 200, response.data


@pytest.mark.django_db
def test_patient_archive_capability_and_include_archived_filter_do_not_exist() -> None:
    admin = User.objects.create_superuser(
        username="patient-no-archive-owner", password="Strong-test-password-123"
    )
    patient = Patient.objects.create(
        file_number="00000001",
        alternate_identifier="NO-ARCHIVE-1",
        first_name="Always",
        last_name="Visible",
        created_by=admin,
        updated_by=admin,
    )
    client = _client_with_permissions("patients.read")

    archive_response = client.post(f"/api/v1/patients/{patient.pk}/archive/")
    archived_filter_response = client.get("/api/v1/patients/", {"include_archived": "true"})
    patient_list = client.get("/api/v1/patients/")

    assert archive_response.status_code == 404
    assert not PermissionCode.objects.filter(code="patients.archive").exists()
    assert archived_filter_response.status_code == 400
    assert patient_list.status_code == 200
    assert patient_list.data["count"] == 1
    assert patient_list.data["results"][0]["id"] == str(patient.pk)


@pytest.mark.django_db
def test_reception_can_choose_doctor_on_create_but_cannot_reassign() -> None:
    admin = User.objects.create_superuser(
        username="patient-doctor-assignment-admin",
        password="Strong-test-password-123",
    )
    active = Doctor.objects.create(
        first_name="Sara", last_name="Doctor", created_by=admin, updated_by=admin
    )
    other = Doctor.objects.create(
        first_name="Other", last_name="Doctor", created_by=admin, updated_by=admin
    )
    inactive = Doctor.objects.create(
        first_name="Inactive",
        last_name="Doctor",
        is_active=False,
        created_by=admin,
        updated_by=admin,
    )
    client = _client_with_permissions(
        "patients.create",
        "patients.read",
        "patients.update",
        "patients.assign_primary_doctor",
        role_code="receptionist",
    )
    path = "/api/v1/patients/assignment-doctors/"
    limited = _client_with_permissions("patients.read")
    assert limited.get(path).status_code == 403
    response = client.get(path)
    assert response.status_code == 200
    assert {row["id"] for row in response.data["results"]} == {str(active.id), str(other.id)}
    assert all(set(row) == {"id", "full_name"} for row in response.data["results"])
    payload = {
        **_complete_profile(),
        "alternate_identifier": "DOCTOR-ASSIGN-RECEPTION",
        "first_name": "Test",
        "last_name": "Patient",
    }
    for selection in ({}, {"primary_doctor_id": None}, {"primary_doctor_id": str(inactive.id)}):
        rejected = client.post("/api/v1/patients/", {**payload, **selection}, format="json")
        assert rejected.status_code == 400
        assert "primary_doctor_id" in {e["field"] for e in rejected.data["error"]["details"]}
    assert not Patient.objects.filter(alternate_identifier="DOCTOR-ASSIGN-RECEPTION").exists()
    created = client.post(
        "/api/v1/patients/", {**payload, "primary_doctor_id": str(active.id)}, format="json"
    )
    assert created.status_code == 201
    patient = Patient.objects.get(pk=created.data["id"])
    detail = f"/api/v1/patients/{patient.pk}/"
    assert (
        client.patch(detail, {"primary_doctor_id": str(other.id)}, format="json").status_code == 403
    )
    patient.refresh_from_db()
    assert patient.primary_doctor_id == active.id


@pytest.mark.django_db
def test_patient_update_cannot_reassign_primary_doctor_without_assignment_permission() -> None:
    admin = User.objects.create_superuser(
        username="patient-doctor-reassignment-admin",
        password="Strong-test-password-123",
    )
    doctor = Doctor.objects.create(
        first_name="Sara",
        last_name="Doctor",
        created_by=admin,
        updated_by=admin,
    )
    patient = Patient.objects.create(
        file_number="00000001",
        alternate_identifier="DOCTOR-ASSIGN-PATCH-1",
        first_name="Test",
        last_name="Patient",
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
    assert not patient.primary_doctor_history.exists()


@pytest.mark.django_db
def test_patient_number_sequence_is_recreated_when_missing() -> None:
    admin = User.objects.create_user(
        username="patient-sequence-recovery-admin",
        password="Strong-test-password-123",
    )
    PatientNumberSequence.objects.filter(pk=1).delete()

    patient = create_patient(
        actor=admin,
        values={
            "alternate_identifier": "SEQUENCE-RECOVERY",
            "first_name": "Sequence",
            "last_name": "Recovery",
        },
    )

    assert patient.file_number == "1"


@pytest.mark.django_db
def test_patient_demographics_required_and_option_catalog_enforced() -> None:
    admin = User.objects.create_superuser(
        username="complete-profile-admin", password="Strong-test-password-123"
    )
    client = APIClient()
    client.force_authenticate(user=admin)
    base = {
        "alternate_identifier": "TEST-REQUIRED-01",
        "first_name": "Test",
        "last_name": "Patient",
    }
    rejected = client.post(
        "/api/v1/patients/",
        {**base, "primary_doctor_id": _creation_profile()["primary_doctor_id"]},
        format="json",
    )
    assert rejected.status_code == 400
    fields = {item["field"] for item in rejected.data["error"]["details"]}
    assert {"gender", "birth_date_jalali", "mobile", "landline", "address"} <= fields
    assert "marital_status" not in fields
    complete = {**base, **_creation_profile()}
    invalid = client.post(
        "/api/v1/patients/", {**complete, "marital_status": "not-configured"}, format="json"
    )
    assert invalid.status_code == 400
    assert "marital_status" in {item["field"] for item in invalid.data["error"]["details"]}
    complete.pop("marital_status")
    created = client.post("/api/v1/patients/", complete, format="json")
    assert created.status_code == 201
    patient_id = created.data["id"]
    assert client.get(f"/api/v1/patients/{patient_id}/").data["marital_status"] == ""
    rejected = client.patch(f"/api/v1/patients/{patient_id}/", {"address": ""}, format="json")
    assert rejected.status_code == 400
    assert Patient.objects.get(pk=patient_id).address == complete["address"]


@pytest.mark.django_db
def test_inactive_patient_options_are_manager_only_and_existing_values_preserved() -> None:
    admin = User.objects.create_superuser(
        username="option-history-admin", password="Strong-test-password-123"
    )
    client = APIClient()
    client.force_authenticate(user=admin)
    profile = _creation_profile()
    created = client.post(
        "/api/v1/patients/",
        {
            **profile,
            "alternate_identifier": "OPTION-HISTORY-1",
            "first_name": "Test",
            "last_name": "Patient",
        },
        format="json",
    )
    assert created.status_code == 201
    option = PatientOption.objects.get(category="marital_status", value="single")
    option.is_active = False
    option.save(update_fields=["is_active"])
    reader = _client_with_permissions("patients.read")
    assert reader.get("/api/v1/patients/options/?include_inactive=true").status_code == 403
    assert client.get("/api/v1/patients/options/?include_inactive=true").status_code == 200
    updated = client.patch(
        f"/api/v1/patients/{created.data['id']}/",
        {"address": "New address", "marital_status": "single"},
        format="json",
        HTTP_X_DR_PATIENT_VERSION=client.get(f"/api/v1/patients/{created.data['id']}/").data[
            "updated_at"
        ],
    )
    assert updated.status_code == 200
    rejected = client.post(
        "/api/v1/patients/",
        {
            **profile,
            "alternate_identifier": "OPTION-HISTORY-2",
            "first_name": "New",
            "last_name": "Patient",
        },
        format="json",
    )
    assert rejected.status_code == 400


@pytest.mark.django_db
def test_patient_version_and_private_summary() -> None:
    client = _client_with_permissions("patients.read", "patients.update", "patients.create")
    base = "/api/v1/patients/"
    created = client.post(
        base,
        {
            **_creation_profile(),
            "alternate_identifier": "TEST-EDIT",
            "first_name": "نمونه",
            "last_name": "آزمون",
        },
        format="json",
    )
    assert created.status_code == 201
    path = base + created.data["id"] + "/"
    row = client.get(path).data
    assert "financial_summary" not in row
    assert client.get(base, {"q": "۰۲۱۰۰۰۰۰۰۰۰"}).data["count"] == 1
    assert client.patch(path, {"first_name": "Test"}, format="json").status_code == 409
    headers = {"HTTP_X_DR_PATIENT_VERSION": row["updated_at"]}
    for name, code in (("اول", 200), ("دوم", 409)):
        assert (
            client.patch(path, {"first_name": name}, format="json", **headers).status_code == code
        )
    saved = client.get(path).data
    assert saved["first_name"] == "اول" and saved["file_number"] == row["file_number"]
    assert _client_with_permissions("patients.read", "finance.reports").get(path).data[
        "financial_summary"
    ] == {
        "balance_rial": 0,
        "installment_remaining_rial": 0,
        "non_installment_debt_rial": 0,
        "credit_rial": 0,
        "installment_reconciliation_gap_rial": 0,
    }


@pytest.mark.django_db
def test_explicit_absence_and_medical_version_are_confidential() -> None:
    user = User.objects.create_superuser(username="medical-version")
    client = APIClient()
    client.force_authenticate(user=user)
    patient = Patient.objects.create(
        file_number="9",
        first_name="Sample",
        last_name="Test",
        alternate_identifier="MED-TEST",
        created_by=user,
        updated_by=user,
    )
    path = f"/api/v1/patients/{patient.pk}/medical/"
    initial = client.get(path).data
    assert initial["confirmed_absent"] == []
    headers = {"HTTP_X_DR_PATIENT_VERSION": initial["version"]}
    result = client.put(path, {"confirmed_absent": ["allergies"]}, format="json", **headers)
    assert result.data["confirmed_absent"] == ["allergies"]
    assert client.put(path, {"allergies": []}, format="json", **headers).status_code == 409
    assert client.put(path, {"allergies": []}, format="json").status_code == 409
    result = client.put(
        path,
        {"allergies": [{"substance": "sample"}]},
        format="json",
        HTTP_X_DR_PATIENT_VERSION=result.data["version"],
    )
    assert result.data["confirmed_absent"] == []
    assert "confirmed_absent" not in client.get(f"/api/v1/patients/{patient.pk}/").data


@pytest.mark.django_db(transaction=True)
def test_two_editors_cannot_overwrite_the_same_version() -> None:
    actor = User.objects.create_superuser(username="concurrent-edit")
    patient = Patient.objects.create(
        file_number="67",
        alternate_identifier="EDIT-67",
        first_name="Test",
        last_name="Sample",
        created_by=actor,
        updated_by=actor,
        **_complete_profile(),
    )
    path = f"/api/v1/patients/{patient.pk}/"
    client = APIClient()
    client.force_authenticate(user=actor)
    version = client.get(path).data["updated_at"]
    barrier = Barrier(2)

    def submit(name: str) -> int:
        close_old_connections()
        try:
            c = APIClient()
            c.force_authenticate(user=User.objects.get(pk=actor.pk))
            barrier.wait(timeout=10)
            return c.patch(
                path, {"first_name": name}, format="json", HTTP_X_DR_PATIENT_VERSION=version
            ).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(submit, ["First", "Second"])) == [200, 409]
    patient.refresh_from_db()
    assert patient.file_number == "67"


@pytest.mark.django_db
def test_patient_summary_has_independent_permission() -> None:
    owner = User.objects.create_superuser(username="summary-owner")
    patient = Patient.objects.create(
        file_number="41",
        alternate_identifier="SUMMARY-41",
        first_name="Sample",
        last_name="Test",
        created_by=owner,
        updated_by=owner,
    )
    client = _client_with_permissions("patients.read", "finance.patient_summary.read")
    response = client.get(f"/api/v1/patients/{patient.pk}/")
    assert response.status_code == 200
    assert response.data["financial_summary"] == {
        "balance_rial": 0,
        "installment_remaining_rial": 0,
        "non_installment_debt_rial": 0,
        "credit_rial": 0,
        "installment_reconciliation_gap_rial": 0,
    }
    assert (
        "financial_summary"
        not in _client_with_permissions("patients.read").get(f"/api/v1/patients/{patient.pk}/").data
    )


@pytest.mark.django_db
def test_reception_directory_last_visit_does_not_grant_past_appointments() -> None:
    from datetime import time, timedelta

    from django.utils import timezone

    from dr_saadat.apps.appointments.models import Appointment

    owner = User.objects.create_superuser(username="last-visit-owner")
    patient = Patient.objects.create(
        file_number="42",
        alternate_identifier="VISIT-42",
        first_name="Sample",
        last_name="Patient",
        created_by=owner,
        updated_by=owner,
    )
    doctor = Doctor.objects.create(
        first_name="Test", last_name="Doctor", created_by=owner, updated_by=owner
    )
    yesterday = timezone.localdate() - timedelta(days=1)
    visit = Appointment.objects.create(
        appointment_number="0000000001",
        patient_id=patient.pk,
        doctor_id=doctor.pk,
        appointment_date=yesterday,
        start_time=time(10),
        duration_minutes=1,
        status=Appointment.Status.ATTENDED,
        created_by=owner,
        updated_by=owner,
    )
    client = _client_with_permissions("patients.read", "appointments.read")
    actor = User.objects.order_by("-pk").first()
    role, _ = Role.objects.get_or_create(code="receptionist", defaults={"name": "Reception"})
    assert actor is not None
    actor.identity_profile.roles.add(role)
    row = client.get("/api/v1/patients/").data["results"][0]
    assert row["last_visit"] == yesterday.isoformat()
    assert client.get(f"/api/v1/appointments/{visit.pk}/").status_code == 404


@pytest.mark.django_db
def test_patient_and_initial_medical_are_created_in_one_permission_checked_transaction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dr_saadat.apps.patients.api import views

    url = "/api/v1/patients/"
    full = _client_with_permissions(
        "patients.create", "patients.read", "patients.update", "clinical.confidential.read"
    )
    limited = _client_with_permissions("patients.create", "patients.read", "patients.update")
    payload = {
        **_creation_profile(),
        "alternate_identifier": "INITIAL-MEDICAL-1",
        "first_name": "Synthetic",
        "last_name": "Patient",
        "initial_medical": {
            "allergies": [{"substance": "Test allergy"}],
            "conditions": [{"name": "Test condition"}],
            "medications": [{"name": "Test medication"}],
        },
    }
    assert limited.post(url, payload, format="json").status_code == 403
    assert (
        full.post(
            url, {**payload, "initial_medical": {"medications": [{}]}}, format="json"
        ).status_code
        == 400
    )
    assert not Patient.objects.exists()
    save_original = views._save_patient_medical

    def fail_after_medical_save(patient: Patient, values: dict[str, Any], request: Request) -> None:
        save_original(patient, values, request)
        assert PatientAllergy.objects.filter(patient=patient).exists()
        raise ValidationError({"initial_medical": "Synthetic rollback after medical write."})

    with monkeypatch.context() as patch:
        patch.setattr(views, "_save_patient_medical", fail_after_medical_save)
        assert full.post(url, payload, format="json").status_code == 400
    assert not Patient.objects.exists()
    assert not PatientAllergy.objects.exists()

    response = full.post(url, payload, format="json")
    assert response.status_code == 201
    assert response.data["file_number"] == "1"
    assert "initial_medical" not in response.data
    p_url = f"{url}{response.data['id']}/"
    assert "initial_medical" not in full.get(p_url).data
    saved = full.get(p_url + "medical/").data
    assert [row["substance"] for row in saved["allergies"]] == ["Test allergy"]
    assert [row["name"] for row in saved["conditions"]] == ["Test condition"]
    assert [row["name"] for row in saved["medications"]] == ["Test medication"]
    assert limited.get(p_url + "medical/").status_code == 403


@pytest.mark.django_db
def test_physical_receipts_are_saved_without_upload_or_medical_access() -> None:
    from dr_saadat.apps.documents.models import PatientDocument

    desk = _client_with_permissions("patients.create", "patients.read", "patients.update")
    clinician = _client_with_permissions(
        "patients.read", "patients.update", "clinical.confidential.read"
    )
    photo = "physical_pre_treatment_photo_received"
    final_photo = "physical_post_treatment_photo_received"
    cbct = "physical_cbct_received"
    created = desk.post(
        "/api/v1/patients/",
        {
            **_creation_profile(),
            "alternate_identifier": "PHYSICAL-FLAGS",
            "first_name": "Test",
            "last_name": "Patient",
            photo: True,
        },
        format="json",
    )
    assert created.status_code == 201, created.data
    path = f"/api/v1/patients/{created.data['id']}/"
    before = desk.get(path).data
    assert before[photo] is True and before[final_photo] is False and before[cbct] is False
    assert desk.get(path + "medical/").status_code == 403
    patched = desk.patch(
        path,
        {final_photo: True, cbct: True},
        format="json",
        HTTP_X_DR_PATIENT_VERSION=before["updated_at"],
    )
    assert patched.status_code == 200, patched.data
    assert patched.data[photo] is True and patched.data[final_photo] is True
    medical = clinician.get(path + "medical/").data
    assert medical[photo] is True and medical[final_photo] is True and medical[cbct] is True
    saved = clinician.put(
        path + "medical/",
        {photo: False, cbct: False},
        format="json",
        HTTP_X_DR_PATIENT_VERSION=medical["version"],
    )
    assert saved.status_code == 200, saved.data
    detail = desk.get(path).data
    assert detail[photo] is False and detail[final_photo] is True and detail[cbct] is False
    assert not PatientDocument.objects.filter(patient_id=created.data["id"]).exists()


@pytest.mark.django_db
def test_change_reference_resolves_exact_edit_and_rejects_empty_required_fields() -> None:
    acl = ("patients.create", "patients.read", "patients.update")
    writer = _client_with_permissions(*acl, "audit.read", "clinical.confidential.read")
    limited = _client_with_permissions(*acl)
    no_clinical = _client_with_permissions(*acl, "audit.read")
    created = writer.post(
        "/api/v1/patients/",
        {
            **_creation_profile(),
            "alternate_identifier": "EDIT-REF-TEST",
            "first_name": "Test",
            "last_name": "Patient",
        },
        format="json",
    )
    assert created.status_code == 201, created.data
    path = f"/api/v1/patients/{created.data['id']}/"
    initial = writer.get(path).data
    for field in (
        "first_name",
        "last_name",
        "birth_date_jalali",
        "mobile",
        "landline",
        "address",
        "gender",
        "alternate_identifier",
    ):
        invalid = writer.patch(
            path, {field: " "}, format="json", HTTP_X_DR_PATIENT_VERSION=initial["updated_at"]
        )
        assert invalid.status_code == 400, (field, invalid.data)
        assert writer.get(path).data["updated_at"] == initial["updated_at"]

    profile_edit = writer.patch(
        path,
        {"alternate_identifier": "NEW-EDIT-REF"},
        format="json",
        HTTP_X_DR_PATIENT_VERSION=initial["updated_at"],
    )
    assert profile_edit.status_code == 200, profile_edit.data
    ref = profile_edit.data["operation_id"]
    assert profile_edit.data["tracking_code"] == "PAT-1"
    assert writer.get(path + "changes/PAT-1/").data["operation_id"] == ref
    assert ref != created.data["id"] and ref != created.data["file_number"]
    lookup = f"{path}changes/{ref}/"
    result = writer.get(lookup)
    assert result.status_code == 200, result.data
    assert result.data["section"] == "profile" and result.data["fields"] == ["alternate_identifier"]
    assert "NEW-EDIT-REF" not in str(result.data)
    assert limited.get(lookup).status_code == 403
    assert (
        writer.get(
            f"/api/v1/patients/00000000-0000-0000-0000-000000000001/changes/{ref}/"
        ).status_code
        == 404
    )

    medical = writer.get(path + "medical/").data
    medical_edit = writer.put(
        path + "medical/",
        {"conditions": [{"name": "Confidential fixture"}]},
        format="json",
        HTTP_X_DR_PATIENT_VERSION=medical["version"],
    )
    assert medical_edit.status_code == 200, medical_edit.data
    medical_ref = medical_edit.data["operation_id"]
    assert medical_edit.data["tracking_code"] == "PAT-2"
    assert medical_ref != ref
    medical_lookup = f"{path}changes/{medical_ref}/"
    found = writer.get(medical_lookup)
    assert found.status_code == 200, found.data
    assert found.data["section"] == "medical" and found.data["fields"] == ["conditions"]
    assert "Confidential fixture" not in str(found.data)
    assert no_clinical.get(medical_lookup).status_code == 404
    assert "operation_id" not in writer.get(path).data


@pytest.mark.django_db
def test_shared_patient_form_updates_profile_and_medical_atomically() -> None:
    acl = ("patients.create", "patients.read", "patients.update")
    writer = _client_with_permissions(*acl, "audit.read", "clinical.confidential.read")
    desk = _client_with_permissions(*acl)
    created = writer.post(
        "/api/v1/patients/",
        {
            **_creation_profile(),
            "alternate_identifier": "SHARED-FORM",
            "first_name": "Test",
            "last_name": "Patient",
        },
        format="json",
    )
    assert created.status_code == 201, created.data
    path = f"/api/v1/patients/{created.data['id']}/"
    before = writer.get(path).data
    headers = {"HTTP_X_DR_PATIENT_VERSION": before["updated_at"]}
    payload = {
        "address": "Synthetic changed address",
        "medical_update": {"conditions": [{"name": "Test condition"}]},
    }
    assert desk.patch(path, payload, format="json", **headers).status_code == 403
    failed = writer.patch(
        path, {**payload, "medical_update": {"conditions": [{}]}}, format="json", **headers
    )
    assert failed.status_code == 400, failed.data
    assert writer.get(path).data["address"] == before["address"]
    assert writer.get(path + "medical/").data["conditions"] == []
    updated = writer.patch(path, payload, format="json", **headers)
    assert updated.status_code == 200, updated.data
    event = writer.get(f"{path}changes/{updated.data['operation_id']}/")
    assert updated.data["tracking_code"] == "PAT-1"
    assert event.data["section"] == "profile_and_medical"
    assert event.data["fields"] == ["address", "conditions"]
    assert writer.get(path).data["address"] == payload["address"]
    assert writer.get(path + "medical/").data["conditions"][0]["name"] == "Test condition"


@pytest.mark.django_db
def test_upgraded_builtin_manager_can_reassign_doctor_and_history_tracks_it() -> None:
    manager = Role.objects.get(code="manager")
    assert manager.permissions.filter(code="patients.assign_primary_doctor").exists()
    account = User.objects.create_user(
        username="doctor-assignment-upgraded-manager", password="Example-test-pass-252"
    )
    profile = IdentityProfile.objects.create(user=account)
    shared = Role.objects.create(code="baseline-patient-editor", name="Baseline patient editor")
    shared.permissions.set(
        PermissionCode.objects.filter(
            code__in=["patients.read", "patients.update", "patients.create"]
        )
    )
    profile.roles.add(manager, shared)
    client = APIClient()
    client.force_authenticate(user=account)
    doctors = [
        Doctor.objects.create(
            first_name=name, last_name="Doctor", created_by=account, updated_by=account
        )
        for name in ("First", "Second")
    ]
    listed = client.get("/api/v1/patients/assignment-doctors/")
    assert listed.status_code == 200 and str(doctors[1].pk) in {
        x["id"] for x in listed.data["results"]
    }
    created = client.post(
        "/api/v1/patients/",
        {
            **_complete_profile(),
            "alternate_identifier": "MANAGER-REASSIGN",
            "first_name": "Test",
            "last_name": "Patient",
            "primary_doctor_id": str(doctors[0].pk),
        },
        format="json",
    )
    assert created.status_code == 201, created.data
    path = f"/api/v1/patients/{created.data['id']}/"
    received = client.get(path).data
    changed = client.patch(
        path,
        {"primary_doctor_id": str(doctors[1].pk)},
        format="json",
        HTTP_X_DR_PATIENT_VERSION=received["updated_at"],
    )
    assert changed.status_code == 200, changed.data
    assert changed.data["primary_doctor_id"] == str(doctors[1].pk)
    assert changed.data["tracking_code"].startswith("PAT-")
    patient = Patient.objects.get(pk=created.data["id"])
    assert patient.primary_doctor_id == doctors[1].pk
    assert patient.primary_doctor_history.count() == 2
