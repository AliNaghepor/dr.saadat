"""Insurer and insurance-contract API tests."""

from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.insurance.models import (
    InsuranceContract,
    Insurer,
    Tariff,
    TariffVersion,
)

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


def _tariff_category_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "code": "REST",
        "name": "Restorative",
        "description": "Restorative procedures",
        "sort_order": 10,
    }
    payload.update(overrides)
    return payload


def _tariff_payload(category_id: str, **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "code": "REST-001",
        "name": "Composite restoration",
        "category_id": category_id,
        "description": "One-surface composite restoration",
    }
    payload.update(overrides)
    return payload


def _tariff_version_payload(**overrides: object) -> dict[str, object]:
    today = timezone.localdate()
    payload: dict[str, object] = {
        "price_rial": 1_250_000,
        "valid_from": (today - timedelta(days=1)).isoformat(),
        "valid_to": today.isoformat(),
        "notes": "Initial tariff release",
    }
    payload.update(overrides)
    return payload


@pytest.mark.django_db
def test_tariff_categories_and_tariffs_are_permissioned_and_audited() -> None:
    denied = _client_with_permissions()
    assert denied.get("/api/v1/insurance/tariff-categories/").status_code == 403
    assert denied.get("/api/v1/insurance/tariffs/").status_code == 403

    client = _client_with_permissions(
        "insurance.tariff_categories.read",
        "insurance.tariff_categories.create",
        "insurance.tariff_categories.update",
        "insurance.tariffs.read",
        "insurance.tariffs.create",
        "insurance.tariffs.update",
    )
    category_response = client.post(
        "/api/v1/insurance/tariff-categories/",
        _tariff_category_payload(code="rest"),
        format="json",
    )
    assert category_response.status_code == 201
    category_id = category_response.data["id"]
    assert category_response.data["code"] == "REST"
    assert AuditEvent.objects.filter(
        module="insurance",
        action="insurance.tariff_category.created",
        object_id=category_id,
    ).exists()

    tariff_response = client.post(
        "/api/v1/insurance/tariffs/",
        _tariff_payload(category_id),
        format="json",
    )
    assert tariff_response.status_code == 201
    tariff_id = tariff_response.data["id"]
    assert tariff_response.data["category_code"] == "REST"
    assert AuditEvent.objects.filter(
        module="insurance",
        action="insurance.tariff.created",
        object_id=tariff_id,
    ).exists()

    updated = client.patch(
        f"/api/v1/insurance/tariffs/{tariff_id}/",
        {"name": "Composite restoration — one surface"},
        format="json",
    )
    assert updated.status_code == 200
    assert updated.data["name"] == "Composite restoration — one surface"
    assert client.get("/api/v1/insurance/tariffs/").data["count"] == 1


@pytest.mark.django_db
def test_tariff_versioning_is_effective_dated_non_overlapping_and_immutable() -> None:
    client = _client_with_permissions(
        "insurance.tariff_categories.create",
        "insurance.tariffs.create",
        "insurance.tariffs.read",
        "insurance.tariff_versions.read",
        "insurance.tariff_versions.create",
    )
    category = client.post(
        "/api/v1/insurance/tariff-categories/",
        _tariff_category_payload(),
        format="json",
    )
    assert category.status_code == 201
    tariff = client.post(
        "/api/v1/insurance/tariffs/",
        _tariff_payload(category.data["id"]),
        format="json",
    )
    assert tariff.status_code == 201
    tariff_id = tariff.data["id"]

    first = client.post(
        f"/api/v1/insurance/tariffs/{tariff_id}/versions/",
        _tariff_version_payload(),
        format="json",
    )
    assert first.status_code == 201
    assert first.data["version_number"] == 1
    assert first.data["price_rial"] == 1_250_000

    today = timezone.localdate()
    yesterday = (today - timedelta(days=1)).isoformat()
    tomorrow = (today + timedelta(days=1)).isoformat()
    resolved_yesterday = client.get(
        f"/api/v1/insurance/tariffs/{tariff_id}/version/",
        {"on": yesterday},
    )
    resolved_today = client.get(
        f"/api/v1/insurance/tariffs/{tariff_id}/version/",
        {"on": today.isoformat()},
    )
    unresolved_tomorrow = client.get(
        f"/api/v1/insurance/tariffs/{tariff_id}/version/",
        {"on": tomorrow},
    )
    assert resolved_yesterday.status_code == 200
    assert resolved_today.status_code == 200
    assert unresolved_tomorrow.status_code == 404

    second = client.post(
        f"/api/v1/insurance/tariffs/{tariff_id}/versions/",
        _tariff_version_payload(
            price_rial=1_400_000,
            valid_from=tomorrow,
            valid_to=None,
        ),
        format="json",
    )
    assert second.status_code == 201
    assert second.data["version_number"] == 2

    overlap = client.post(
        f"/api/v1/insurance/tariffs/{tariff_id}/versions/",
        _tariff_version_payload(
            price_rial=1_500_000,
            valid_from=today.isoformat(),
            valid_to=None,
        ),
        format="json",
    )
    assert overlap.status_code == 409

    resolved_tomorrow = client.get(
        f"/api/v1/insurance/tariffs/{tariff_id}/version/",
        {"on": tomorrow},
    )
    assert resolved_tomorrow.status_code == 200
    assert resolved_tomorrow.data["version_number"] == 2
    assert resolved_tomorrow.data["price_rial"] == 1_400_000

    catalogue = client.get("/api/v1/insurance/tariffs/", {"include_current_version": "true"})
    assert catalogue.status_code == 200
    row = next(row for row in catalogue.data["results"] if row["id"] == tariff_id)
    assert row["current_version"]["version_number"] == 1
    assert row["current_version"]["price_rial"] == 1_250_000
    limited = _client_with_permissions("insurance.tariffs.read")
    assert (
        limited.get("/api/v1/insurance/tariffs/", {"include_current_version": "true"}).status_code
        == 403
    )
    ordinary = limited.get("/api/v1/insurance/tariffs/")
    assert ordinary.status_code == 200
    assert "current_version" not in ordinary.data["results"][0]

    versions = client.get(f"/api/v1/insurance/tariffs/{tariff_id}/versions/")
    assert versions.status_code == 200
    assert versions.data["count"] == 2
    assert (
        client.patch(
            f"/api/v1/insurance/tariffs/{tariff_id}/versions/",
            {"price_rial": 1},
            format="json",
        ).status_code
        == 405
    )
    assert TariffVersion.objects.filter(tariff_id=tariff_id).count() == 2
    assert (
        AuditEvent.objects.filter(
            module="insurance",
            action="insurance.tariff_version.created",
        ).count()
        == 2
    )


@pytest.mark.django_db
def test_tariff_creation_requires_active_category_and_versions_require_active_tariff() -> None:
    client = _client_with_permissions(
        "insurance.tariff_categories.create",
        "insurance.tariffs.create",
        "insurance.tariffs.update",
        "insurance.tariff_versions.create",
    )
    inactive_category = client.post(
        "/api/v1/insurance/tariff-categories/",
        _tariff_category_payload(code="INACTIVE", is_active=False),
        format="json",
    )
    assert inactive_category.status_code == 201

    rejected_tariff = client.post(
        "/api/v1/insurance/tariffs/",
        _tariff_payload(inactive_category.data["id"]),
        format="json",
    )
    assert rejected_tariff.status_code == 400

    category = client.post(
        "/api/v1/insurance/tariff-categories/",
        _tariff_category_payload(code="ACTIVE", name="Active category"),
        format="json",
    )
    tariff = client.post(
        "/api/v1/insurance/tariffs/",
        _tariff_payload(category.data["id"]),
        format="json",
    )
    assert tariff.status_code == 201
    tariff_id = tariff.data["id"]

    deactivated = client.patch(
        f"/api/v1/insurance/tariffs/{tariff_id}/",
        {"is_active": False},
        format="json",
    )
    assert deactivated.status_code == 200
    rejected_version = client.post(
        f"/api/v1/insurance/tariffs/{tariff_id}/versions/",
        _tariff_version_payload(),
        format="json",
    )
    assert rejected_version.status_code == 400
    assert Tariff.objects.get(pk=tariff_id).versions.count() == 0


@pytest.mark.django_db
def test_tariff_category_cannot_change_after_price_versions_exist() -> None:
    client = _client_with_permissions(
        "insurance.tariff_categories.create",
        "insurance.tariffs.create",
        "insurance.tariffs.update",
        "insurance.tariff_versions.create",
    )
    first_category = client.post(
        "/api/v1/insurance/tariff-categories/",
        _tariff_category_payload(code="FIRST"),
        format="json",
    )
    second_category = client.post(
        "/api/v1/insurance/tariff-categories/",
        _tariff_category_payload(code="SECOND", name="Second category"),
        format="json",
    )
    tariff = client.post(
        "/api/v1/insurance/tariffs/",
        _tariff_payload(first_category.data["id"]),
        format="json",
    )
    assert tariff.status_code == 201
    tariff_id = tariff.data["id"]
    version = client.post(
        f"/api/v1/insurance/tariffs/{tariff_id}/versions/",
        _tariff_version_payload(),
        format="json",
    )
    assert version.status_code == 201

    changed = client.patch(
        f"/api/v1/insurance/tariffs/{tariff_id}/",
        {"category_id": second_category.data["id"]},
        format="json",
    )
    assert changed.status_code == 409
    assert str(Tariff.objects.get(pk=tariff_id).category_id) == first_category.data["id"]


@pytest.mark.django_db
def test_contract_franchise_percentage_is_configurable_audited_and_immutable_after_activation() -> (
    None
):
    client = _client_with_permissions(
        "insurance.insurers.create",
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
        _contract_payload(insurer_response.data["id"], franchise_percent="10.25"),
        format="json",
    )
    assert created.status_code == 201
    contract_id = created.data["id"]
    assert created.data["franchise_percent"] == "10.25"
    assert AuditEvent.objects.filter(
        module="insurance",
        action="insurance.contract.created",
        object_id=contract_id,
        after_data__franchise_percent="10.25",
    ).exists()

    updated = client.patch(
        f"/api/v1/insurance/contracts/{contract_id}/",
        {"franchise_percent": "12.50"},
        format="json",
    )
    assert updated.status_code == 200
    assert updated.data["franchise_percent"] == "12.50"

    activated = client.post(f"/api/v1/insurance/contracts/{contract_id}/activate/")
    assert activated.status_code == 200
    assert activated.data["franchise_percent"] == "12.50"

    immutable = client.patch(
        f"/api/v1/insurance/contracts/{contract_id}/",
        {"franchise_percent": "15.00"},
        format="json",
    )
    assert immutable.status_code == 409


@pytest.mark.django_db
def test_contract_franchise_percentage_defaults_to_zero_and_rejects_out_of_range_values() -> None:
    client = _client_with_permissions(
        "insurance.insurers.create",
        "insurance.contracts.create",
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
    assert created.data["franchise_percent"] == "0.00"

    for invalid_percent in ("-0.01", "100.01", "1.234"):
        response = client.post(
            "/api/v1/insurance/contracts/",
            _contract_payload(
                insurer_response.data["id"],
                contract_number=f"INVALID-{invalid_percent}",
                franchise_percent=invalid_percent,
            ),
            format="json",
        )
        assert response.status_code == 400
    assert InsuranceContract.objects.count() == 1


@pytest.mark.django_db
def test_optional_insurer_clinic_cap_persists_clears_and_has_atomic_tracking() -> None:
    client = _client_with_permissions(
        "insurance.insurers.read",
        "insurance.insurers.create",
        "insurance.insurers.update",
    )
    root = "/api/v1/insurance/insurers/"
    created = client.post(root, _insurer_payload(), format="json")
    assert created.status_code == 201
    assert created.data["clinic_commitment_cap_rial"] is None
    create_code = created.data["tracking_code"]
    assert create_code.startswith("INS-")
    detail = root + created.data["id"] + "/"
    assert AuditEvent.objects.get(tracking_code=create_code).action == "insurance.insurer.created"

    updated = client.patch(detail, {"clinic_commitment_cap_rial": 1234000}, format="json")
    assert updated.status_code == 200
    assert updated.data["clinic_commitment_cap_rial"] == 1234000
    updated_event = AuditEvent.objects.get(tracking_code=updated.data["tracking_code"])
    assert updated_event.after_data is not None
    assert updated_event.after_data["clinic_commitment_cap_rial"] == 1234000

    for invalid in [0, -1, 0.25, 1_000_000_000_000_000]:
        rejected = client.patch(detail, {"clinic_commitment_cap_rial": invalid}, format="json")
        assert rejected.status_code == 400
    assert client.get(detail).data["clinic_commitment_cap_rial"] == 1234000
    assert client.get(root).data["results"][0]["clinic_commitment_cap_rial"] == 1234000
    assert "tracking_code" not in client.get(detail).data

    cleared = client.patch(detail, {"clinic_commitment_cap_rial": None}, format="json")
    assert cleared.status_code == 200
    assert cleared.data["clinic_commitment_cap_rial"] is None
    event = AuditEvent.objects.get(tracking_code=cleared.data["tracking_code"])
    assert event.before_data is not None and event.after_data is not None
    assert event.before_data["clinic_commitment_cap_rial"] == 1234000
    assert event.after_data["clinic_commitment_cap_rial"] is None
