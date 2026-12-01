"""Insurer and insurance-contract API tests."""

from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.insurance.models import InsuranceContract, Insurer

User = get_user_model()


def _client_with_permissions(*codes: str) -> APIClient:
    user = User.objects.create_user(
        username=f"insurance-user-{User.objects.count()}",
        password="Strong-test-password-123",
    )
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(
        code=f"insurance_test_role_{User.objects.count()}",
        name="Insurance test role",
    )
    role.permissions.set(PermissionCode.objects.filter(code__in=codes))
    profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _insurer_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "code": "INS-A",
        "name": "Example Insurance",
        "contact_person": "Claims desk",
        "phone": "02100000000",
        "email": "claims@example.test",
        "address": "Tehran",
        "notes": "Test insurer",
    }
    payload.update(overrides)
    return payload


def _contract_payload(insurer_id: str, **overrides: object) -> dict[str, object]:
    today = timezone.localdate()
    payload: dict[str, object] = {
        "insurer_id": insurer_id,
        "contract_number": "CTR-001",
        "name": "General clinic agreement",
        "valid_from": (today - timedelta(days=1)).isoformat(),
        "valid_to": (today + timedelta(days=365)).isoformat(),
        "notes": "Draft terms",
    }
    payload.update(overrides)
    return payload


@pytest.mark.django_db
def test_insurer_create_update_and_read_are_permissioned_and_audited() -> None:
    denied = _client_with_permissions()
    assert denied.get("/api/v1/insurance/insurers/").status_code == 403
    assert (
        denied.post("/api/v1/insurance/insurers/", _insurer_payload(), format="json").status_code
        == 403
    )

    client = _client_with_permissions(
        "insurance.insurers.read",
        "insurance.insurers.create",
        "insurance.insurers.update",
    )
    created = client.post(
        "/api/v1/insurance/insurers/",
        _insurer_payload(code="ins-a"),
        format="json",
    )

    assert created.status_code == 201
    insurer_id = created.data["id"]
    assert created.data["code"] == "INS-A"
    assert created.data["is_active"] is True
    assert AuditEvent.objects.filter(
        module="insurance",
        action="insurance.insurer.created",
        object_id=insurer_id,
    ).exists()

    updated = client.patch(
        f"/api/v1/insurance/insurers/{insurer_id}/",
        {"contact_person": "Updated desk"},
        format="json",
    )
    assert updated.status_code == 200
    assert updated.data["contact_person"] == "Updated desk"
    assert AuditEvent.objects.filter(
        module="insurance",
        action="insurance.insurer.updated",
        object_id=insurer_id,
    ).exists()
    assert client.get("/api/v1/insurance/insurers/").data["count"] == 1


@pytest.mark.django_db
def test_insurer_code_and_name_are_unique_without_case_variants() -> None:
    client = _client_with_permissions("insurance.insurers.create")
    first = client.post("/api/v1/insurance/insurers/", _insurer_payload(), format="json")
    assert first.status_code == 201

    duplicate_code = client.post(
        "/api/v1/insurance/insurers/",
        _insurer_payload(code="ins-a", name="Another insurer"),
        format="json",
    )
    duplicate_name = client.post(
        "/api/v1/insurance/insurers/",
        _insurer_payload(code="INS-B", name="example insurance"),
        format="json",
    )

    assert duplicate_code.status_code == 409
    assert duplicate_name.status_code == 409
    assert Insurer.objects.count() == 1


@pytest.mark.django_db
def test_contract_draft_activation_immutability_and_effective_date_filter() -> None:
    client = _client_with_permissions(
        "insurance.insurers.create",
        "insurance.insurers.read",
        "insurance.contracts.create",
        "insurance.contracts.read",
        "insurance.contracts.update",
        "insurance.contracts.activate",
    )
    insurer_response = client.post(
        "/api/v1/insurance/insurers/",
        _insurer_payload(),
        format="json",
    )
    assert insurer_response.status_code == 201

    created = client.post(
        "/api/v1/insurance/contracts/",
        _contract_payload(insurer_response.data["id"]),
        format="json",
    )
    assert created.status_code == 201
    contract_id = created.data["id"]
    assert created.data["status"] == InsuranceContract.Status.DRAFT
    assert created.data["is_valid_today"] is False

    updated = client.patch(
        f"/api/v1/insurance/contracts/{contract_id}/",
        {"notes": "Approved draft text"},
        format="json",
    )
    assert updated.status_code == 200

    activated = client.post(f"/api/v1/insurance/contracts/{contract_id}/activate/")
    assert activated.status_code == 200
    assert activated.data["status"] == InsuranceContract.Status.ACTIVE
    assert activated.data["is_valid_today"] is True
    assert AuditEvent.objects.filter(
        module="insurance",
        action="insurance.contract.activated",
        object_id=contract_id,
    ).exists()

    immutable = client.patch(
        f"/api/v1/insurance/contracts/{contract_id}/",
        {"notes": "Must not change"},
        format="json",
    )
    assert immutable.status_code == 409

    today = timezone.localdate().isoformat()
    valid_contracts = client.get(
        "/api/v1/insurance/contracts/",
        {"valid_on": today},
    )
    assert valid_contracts.status_code == 200
    assert valid_contracts.data["count"] == 1


@pytest.mark.django_db
def test_contract_rejects_inactive_insurer_and_invalid_date_range() -> None:
    client = _client_with_permissions(
        "insurance.insurers.create",
        "insurance.contracts.create",
    )
    inactive = client.post(
        "/api/v1/insurance/insurers/",
        _insurer_payload(code="INS-X", is_active=False),
        format="json",
    )
    assert inactive.status_code == 201

    inactive_contract = client.post(
        "/api/v1/insurance/contracts/",
        _contract_payload(inactive.data["id"]),
        format="json",
    )
    assert inactive_contract.status_code == 400

    active = client.post(
        "/api/v1/insurance/insurers/",
        _insurer_payload(code="INS-Y", name="Second insurer"),
        format="json",
    )
    assert active.status_code == 201
    today = timezone.localdate()
    invalid_dates = client.post(
        "/api/v1/insurance/contracts/",
        _contract_payload(
            active.data["id"],
            valid_from=(today + timedelta(days=10)).isoformat(),
            valid_to=(today + timedelta(days=9)).isoformat(),
        ),
        format="json",
    )
    assert invalid_dates.status_code == 400
    assert InsuranceContract.objects.count() == 0


@pytest.mark.django_db
def test_contract_read_create_update_and_activate_permissions_are_independent() -> None:
    owner = User.objects.create_superuser(
        username="insurance-contract-owner",
        password="Strong-test-password-123",
    )
    insurer = Insurer.objects.create(
        code="OWNER",
        name="Owner insurer",
        created_by=owner,
        updated_by=owner,
    )
    contract = InsuranceContract.objects.create(
        insurer=insurer,
        contract_number="OWNER-1",
        name="Owner contract",
        valid_from=timezone.localdate(),
        created_by=owner,
        updated_by=owner,
    )

    reader = _client_with_permissions("insurance.contracts.read")
    assert reader.get(f"/api/v1/insurance/contracts/{contract.pk}/").status_code == 200
    assert (
        reader.patch(
            f"/api/v1/insurance/contracts/{contract.pk}/",
            {"notes": "No update permission"},
            format="json",
        ).status_code
        == 403
    )
    assert reader.post(f"/api/v1/insurance/contracts/{contract.pk}/activate/").status_code == 403
