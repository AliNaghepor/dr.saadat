import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from dr_saadat.apps.organizations.models import Organization, PatientOrganizationHistory
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.patients.tests.profiles import complete_creation_profile

User = get_user_model()


@pytest.mark.django_db
def test_organization_create_search_and_patient_assignment_history() -> None:
    admin = User.objects.create_superuser(
        username="org-admin",
        password="Strong-test-password-123",
    )
    client = APIClient()
    client.force_authenticate(user=admin)

    created = client.post(
        "/api/v1/organizations/",
        {
            "name": "دانشگاه نمونه",
            "code": "UNI-01",
            "phone": "02112345678",
            "address": "تهران",
            "contact_person": "واحد آموزش",
        },
        format="json",
    )
    assert created.status_code == 201
    organization_id = created.data["id"]

    patient_response = client.post(
        "/api/v1/patients/",
        {
            **complete_creation_profile(),
            "alternate_identifier": "ORG-PAT-001",
            "first_name": "آرمان",
            "last_name": "احمدی",
            "organization_id": organization_id,
        },
        format="json",
    )
    assert patient_response.status_code == 201
    patient = Patient.objects.get(pk=patient_response.data["id"])
    assert patient.organization_id == organization_id
    assert (
        PatientOrganizationHistory.objects.filter(
            patient=patient,
            ended_at__isnull=True,
        ).count()
        == 1
    )

    second = client.post(
        "/api/v1/organizations/",
        {"name": "شرکت دوم", "code": "ORG-02"},
        format="json",
    )
    assert second.status_code == 201
    changed = client.patch(
        f"/api/v1/patients/{patient.pk}/",
        {"organization_id": second.data["id"]},
        format="json",
    )
    assert changed.status_code == 200
    assert changed.data["organization_id"] == second.data["id"]

    history = client.get(f"/api/v1/patients/{patient.pk}/organization-history/")
    assert history.status_code == 200
    assert len(history.data) == 2
    assert history.data[0]["ended_at"] is None
    assert history.data[1]["ended_at"] is not None

    search = client.get("/api/v1/organizations/", {"q": "UNI-01"})
    assert search.status_code == 200
    assert [row["id"] for row in search.data["results"]] == [organization_id]


@pytest.mark.django_db
def test_organization_names_are_case_insensitively_unique() -> None:
    admin = User.objects.create_superuser(
        username="org-duplicate-admin",
        password="Strong-test-password-123",
    )
    client = APIClient()
    client.force_authenticate(user=admin)
    first = client.post(
        "/api/v1/organizations/",
        {"name": "Dental Center"},
        format="json",
    )
    duplicate = client.post(
        "/api/v1/organizations/",
        {"name": "dental center"},
        format="json",
    )
    assert first.status_code == 201
    assert duplicate.status_code == 400
    assert Organization.objects.count() == 1


@pytest.mark.django_db
def test_inactive_organization_cannot_be_assigned_to_new_patient() -> None:
    admin = User.objects.create_superuser(
        username="org-inactive-admin",
        password="Strong-test-password-123",
    )
    client = APIClient()
    client.force_authenticate(user=admin)
    created = client.post(
        "/api/v1/organizations/",
        {"name": "Inactive Org"},
        format="json",
    )
    organization = Organization.objects.get(pk=created.data["id"])
    organization.is_active = False
    organization.save(update_fields=["is_active"])
    response = client.post(
        "/api/v1/patients/",
        {
            **complete_creation_profile(),
            "alternate_identifier": "ORG-PAT-002",
            "first_name": "Test",
            "last_name": "Patient",
            "organization_id": organization.pk,
        },
        format="json",
    )
    assert response.status_code == 400
    assert Patient.objects.count() == 0


@pytest.mark.django_db
def test_organization_management_requires_explicit_permission() -> None:
    user = User.objects.create_user(
        username="org-no-permission",
        password="Strong-test-password-123",
    )
    client = APIClient()
    client.force_authenticate(user=user)
    response = client.post(
        "/api/v1/organizations/",
        {"name": "Forbidden"},
        format="json",
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_organization_write_rejects_server_managed_fields() -> None:
    admin = User.objects.create_superuser(
        username="org-overpost-admin", password="Strong-test-password-123"
    )
    client = APIClient()
    client.force_authenticate(user=admin)

    created = client.post(
        "/api/v1/organizations/",
        {"name": "Overpost Org", "created_by": admin.pk, "patient_count": 100},
        format="json",
    )
    assert created.status_code == 400
    assert not Organization.objects.filter(name="Overpost Org").exists()

    organization = Organization.objects.create(
        name="Existing Org", created_by=admin, updated_by=admin
    )
    updated = client.patch(
        f"/api/v1/organizations/{organization.pk}/",
        {"updated_at": "2099-01-01T00:00:00Z"},
        format="json",
    )
    assert updated.status_code == 400
    organization.refresh_from_db()
    assert organization.name == "Existing Org"
