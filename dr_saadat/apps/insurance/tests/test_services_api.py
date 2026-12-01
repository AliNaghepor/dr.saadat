"""Insurance service catalog API regression tests."""

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from rest_framework.test import APIClient

from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.insurance.models import (
    InsuranceService,
    InsuranceTariffVersion,
    Insurer,
)

User = get_user_model()


def _client_with_permissions(*codes: str) -> APIClient:
    user = User.objects.create_user(
        username=f"insurance-service-user-{User.objects.count()}",
        password="Strong-test-password-123",
    )
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(
        code=f"insurance_service_test_role_{User.objects.count()}",
        name="Insurance service test role",
    )
    role.permissions.set(PermissionCode.objects.filter(code__in=codes))
    profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _create_insurer(client: APIClient, *, code: str = "INS-A", active: bool = True) -> str:
    response = client.post(
        "/api/v1/insurance/insurers/",
        {
            "code": code,
            "name": f"{code} Insurance",
            "is_active": active,
        },
        format="json",
    )
    if response.status_code != 201:
        raise AssertionError(response.data)
    return str(response.data["id"])


def _service_payload(insurer_id: str, **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "insurer_id": insurer_id,
        "code": "DNT-001",
        "title": "Composite restoration — one surface",
        "description": "Covered dental procedure",
    }
    payload.update(overrides)
    return payload


@pytest.mark.django_db
def test_insurance_services_are_permissioned_audited_searchable_and_updatable() -> None:
    denied = _client_with_permissions("insurance.insurers.create")
    insurer_id = _create_insurer(denied)
    assert denied.get("/api/v1/insurance/services/").status_code == 403
    assert (
        denied.post(
            "/api/v1/insurance/services/",
            _service_payload(insurer_id),
            format="json",
        ).status_code
        == 403
    )

    client = _client_with_permissions(
        "insurance.insurers.create",
        "insurance.services.read",
        "insurance.services.create",
        "insurance.services.update",
    )
    insurer_id = _create_insurer(client, code="INS-B")
    created = client.post(
        "/api/v1/insurance/services/",
        _service_payload(insurer_id, code="dnt-001"),
        format="json",
    )
    assert created.status_code == 201
    service_id = created.data["id"]
    assert created.data["code"] == "DNT-001"
    assert str(created.data["insurer_id"]) == insurer_id

    reader = _client_with_permissions("insurance.services.read")
    detail_url = f"/api/v1/insurance/services/{created.data['id']}/"
    assert reader.get(detail_url).status_code == 200
    denied_update = reader.patch(
        detail_url,
        {"title": "Unauthorized update"},
        format="json",
    )
    assert denied_update.status_code == 403

    assert AuditEvent.objects.filter(
        module="insurance",
        action="insurance.service.created",
        object_id=service_id,
    ).exists()

    updated = client.patch(
        f"/api/v1/insurance/services/{service_id}/",
        {"title": "Composite restoration"},
        format="json",
    )
    assert updated.status_code == 200
    assert updated.data["title"] == "Composite restoration"
    assert AuditEvent.objects.filter(
        module="insurance",
        action="insurance.service.updated",
        object_id=service_id,
    ).exists()

    listed = client.get(
        "/api/v1/insurance/services/",
        {"insurer_id": insurer_id, "q": "DNT-001", "is_active": "true"},
    )
    assert listed.status_code == 200
    assert listed.data["count"] == 1
    assert listed.data["results"][0]["id"] == service_id


@pytest.mark.django_db
def test_service_code_is_unique_per_insurer_case_insensitively() -> None:
    client = _client_with_permissions("insurance.insurers.create", "insurance.services.create")
    insurer_a = _create_insurer(client, code="INS-A")
    insurer_b = _create_insurer(client, code="INS-B")

    first = client.post(
        "/api/v1/insurance/services/",
        _service_payload(insurer_a),
        format="json",
    )
    duplicate = client.post(
        "/api/v1/insurance/services/",
        _service_payload(insurer_a, code="dnt-001", title="Duplicate code"),
        format="json",
    )
    same_code_for_other_insurer = client.post(
        "/api/v1/insurance/services/",
        _service_payload(insurer_b),
        format="json",
    )

    assert first.status_code == 201
    assert duplicate.status_code == 409
    assert same_code_for_other_insurer.status_code == 201
    assert InsuranceService.objects.count() == 2

    # Exercise the database constraint directly, bypassing API normalization.
    actor = User.objects.order_by("-pk").get()
    insurer = Insurer.objects.get(pk=insurer_a)
    with pytest.raises(IntegrityError), transaction.atomic():
        InsuranceService.objects.create(
            insurer=insurer,
            code="dnt-001",
            title="Direct ORM duplicate",
            created_by=actor,
            updated_by=actor,
        )


@pytest.mark.django_db
def test_service_requires_active_insurer_and_rejects_overposting() -> None:
    client = _client_with_permissions("insurance.insurers.create", "insurance.services.create")
    inactive_insurer = _create_insurer(client, code="INS-OFF", active=False)

    inactive = client.post(
        "/api/v1/insurance/services/",
        _service_payload(inactive_insurer),
        format="json",
    )
    assert inactive.status_code == 400
    assert InsuranceService.objects.count() == 0

    active_insurer = _create_insurer(client, code="INS-ON")
    invalid = client.post(
        "/api/v1/insurance/services/",
        _service_payload(active_insurer, unexpected_field="must be rejected"),
        format="json",
    )
    assert invalid.status_code == 400

    invalid_code = client.post(
        "/api/v1/insurance/services/",
        _service_payload(active_insurer, code="bad code"),
        format="json",
    )
    assert invalid_code.status_code == 400


@pytest.mark.django_db
def test_service_update_does_not_allow_changing_its_identity_or_deleting_history() -> None:
    client = _client_with_permissions(
        "insurance.insurers.create",
        "insurance.services.create",
        "insurance.services.read",
        "insurance.services.update",
    )
    insurer_id = _create_insurer(client)
    created = client.post(
        "/api/v1/insurance/services/",
        _service_payload(insurer_id),
        format="json",
    )
    service_id = created.data["id"]

    code_change = client.patch(
        f"/api/v1/insurance/services/{service_id}/",
        {"code": "DNT-002"},
        format="json",
    )
    assert code_change.status_code == 400

    deactivated = client.patch(
        f"/api/v1/insurance/services/{service_id}/",
        {"is_active": False},
        format="json",
    )
    assert deactivated.status_code == 200
    assert deactivated.data["is_active"] is False
    assert (
        client.get(
            "/api/v1/insurance/services/",
            {"is_active": "false"},
        ).data["count"]
        == 1
    )
    assert client.delete(f"/api/v1/insurance/services/{service_id}/").status_code == 405
    assert InsuranceService.objects.filter(pk=service_id).exists()


@pytest.mark.django_db
def test_contract_service_tariffs_are_versioned_non_overlapping_and_contract_scoped() -> None:
    client = _client_with_permissions(
        "insurance.insurers.create",
        "insurance.services.create",
        "insurance.contracts.create",
        "insurance.contract_service_tariffs.read",
        "insurance.contract_service_tariffs.create",
    )
    insurer_id = _create_insurer(client, code="INS-TARIFF-A")
    other_insurer_id = _create_insurer(client, code="INS-TARIFF-B")

    contract_response = client.post(
        "/api/v1/insurance/contracts/",
        {
            "insurer_id": insurer_id,
            "contract_number": "CONTRACT-TARIFF-A",
            "name": "Contract tariff test",
            "valid_from": "2026-01-01",
            "valid_to": "2027-12-31",
        },
        format="json",
    )
    assert contract_response.status_code == 201, contract_response.data
    contract_id = contract_response.data["id"]

    service_response = client.post(
        "/api/v1/insurance/services/",
        _service_payload(insurer_id, code="TARIFF-SVC-A"),
        format="json",
    )
    other_service_response = client.post(
        "/api/v1/insurance/services/",
        _service_payload(other_insurer_id, code="TARIFF-SVC-B"),
        format="json",
    )
    assert service_response.status_code == 201
    assert other_service_response.status_code == 201

    url = f"/api/v1/insurance/contracts/{contract_id}/service-tariffs/"
    payload = {
        "insurance_service_id": service_response.data["id"],
        "price_rial": 1000,
        "valid_from": "2026-01-01",
        "valid_to": "2026-12-31",
    }
    first = client.post(url, payload, format="json")
    overlap = client.post(
        url,
        {**payload, "valid_from": "2026-06-01", "valid_to": "2027-01-01"},
        format="json",
    )
    next_version = client.post(
        url,
        {**payload, "price_rial": 1200, "valid_from": "2027-01-01", "valid_to": "2027-12-31"},
        format="json",
    )
    wrong_insurer = client.post(
        url,
        {**payload, "insurance_service_id": other_service_response.data["id"]},
        format="json",
    )

    assert first.status_code == 201, first.data
    assert first.data["version_number"] == 1
    assert overlap.status_code == 409
    assert next_version.status_code == 201, next_version.data
    assert next_version.data["version_number"] == 2
    assert wrong_insurer.status_code == 400
    assert AuditEvent.objects.filter(
        module="insurance",
        action="insurance.contract_service_tariff.created",
        object_id=first.data["id"],
    ).exists()

    listed = client.get(url, {"valid_on": "2027-06-01"})
    assert listed.status_code == 200
    assert listed.data["count"] == 1
    assert listed.data["results"][0]["id"] == next_version.data["id"]



@pytest.mark.django_db
def test_insurer_tariff_versions_activate_only_within_their_own_insurer() -> None:
    client = _client_with_permissions(
        "insurance.insurers.create",
        "insurance.tariff_versions.read",
        "insurance.tariff_versions.create",
    )
    first_id = _create_insurer(client, code="INS11-V1")
    second_id = _create_insurer(client, code="INS11-V2")

    def create_version(insurer_id: str, code: str, price: int):
        return client.post(
            f"/api/v1/insurance/insurers/{insurer_id}/tariff-versions/",
            {
                "notes": "annual catalogue",
                "items": [
                    {"code": code, "description": "Dental service", "price_rial": price}
                ],
            },
            format="json",
        )

    first_v1 = create_version(first_id, "A-01", 1000)
    second_v1 = create_version(second_id, "B-01", 2000)
    first_v2 = create_version(first_id, "A-01", 1200)

    assert first_v1.status_code == 201, first_v1.data
    assert second_v1.status_code == 201, second_v1.data
    assert first_v2.status_code == 201, first_v2.data
    assert first_v1.data["version_number"] == 1
    assert second_v1.data["version_number"] == 1
    assert first_v2.data["version_number"] == 2

    first_versions = list(
        InsuranceTariffVersion.objects.filter(insurer_id=first_id).order_by("version_number")
    )
    second_versions = list(InsuranceTariffVersion.objects.filter(insurer_id=second_id))
    assert [version.is_active for version in first_versions] == [False, True]
    assert [version.is_active for version in second_versions] == [True]
    assert first_versions[0].items.get().price_rial == 1000
    assert first_versions[1].items.get().price_rial == 1200
