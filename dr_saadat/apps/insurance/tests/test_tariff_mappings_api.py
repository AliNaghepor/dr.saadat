"""Regression tests for tariff-to-insurer-service mapping lifecycle."""

from typing import Any

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.insurance.models import (
    InsuranceService,
    Insurer,
    Tariff,
    TariffCategory,
    TariffInsuranceServiceMapping,
)

User = get_user_model()


def _mapping_client(*permissions: str) -> tuple[Any, APIClient]:
    user = User.objects.create_user(
        username=f"tariff-mapping-{User.objects.count()}",
        password="Strong-test-password-123",
    )
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(
        code=f"tariff_mapping_role_{User.objects.count()}",
        name="Tariff mapping test role",
    )
    role.permissions.set(PermissionCode.objects.filter(code__in=permissions))
    profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    return user, client


def _references(actor: Any) -> tuple[Tariff, InsuranceService]:
    insurer = Insurer.objects.create(
        code=f"INS-{Insurer.objects.count() + 1}",
        name=f"Insurer {Insurer.objects.count() + 1}",
        created_by=actor,
        updated_by=actor,
    )
    category = TariffCategory.objects.create(
        code=f"CAT-{TariffCategory.objects.count() + 1}",
        name=f"Category {TariffCategory.objects.count() + 1}",
        created_by=actor,
        updated_by=actor,
    )
    tariff = Tariff.objects.create(
        code=f"TAR-{Tariff.objects.count() + 1}",
        name="Composite restoration",
        category=category,
        created_by=actor,
        updated_by=actor,
    )
    service = InsuranceService.objects.create(
        insurer=insurer,
        code="INS-REST-01",
        title="Insured restoration",
        created_by=actor,
        updated_by=actor,
    )
    return tariff, service


@pytest.mark.django_db
def test_tariff_mapping_lifecycle_is_permissioned_audited_and_filterable() -> None:
    actor, client = _mapping_client(
        "insurance.tariff_mappings.read",
        "insurance.tariff_mappings.create",
        "insurance.tariff_mappings.update",
    )
    tariff, service = _references(actor)
    payload = {"tariff_id": str(tariff.pk), "insurance_service_id": str(service.pk)}

    created = client.post("/api/v1/insurance/tariff-mappings/", payload, format="json")
    assert created.status_code == 201, created.data
    mapping_id = created.data["id"]
    assert created.data["tariff_code"] == tariff.code
    assert created.data["insurance_service_code"] == service.code
    assert AuditEvent.objects.filter(
        action="insurance.tariff_mapping.created", object_id=mapping_id
    ).exists()

    duplicate = client.post("/api/v1/insurance/tariff-mappings/", payload, format="json")
    assert duplicate.status_code == 409

    listed = client.get(
        "/api/v1/insurance/tariff-mappings/",
        {"tariff_id": str(tariff.pk), "insurer_id": str(service.insurer_id)},
    )
    assert listed.status_code == 200
    assert listed.data["count"] == 1

    detail_url = f"/api/v1/insurance/tariff-mappings/{mapping_id}/"
    deactivated = client.patch(detail_url, {"is_active": False}, format="json")
    assert deactivated.status_code == 200
    assert deactivated.data["is_active"] is False
    assert AuditEvent.objects.filter(
        action="insurance.tariff_mapping.updated", object_id=mapping_id
    ).exists()

    replacement = client.post("/api/v1/insurance/tariff-mappings/", payload, format="json")
    assert replacement.status_code == 201, replacement.data
    assert replacement.data["id"] != mapping_id
    assert (
        TariffInsuranceServiceMapping.objects.filter(
            tariff=tariff, insurance_service=service, is_active=True
        ).count()
        == 1
    )


@pytest.mark.django_db
def test_tariff_mapping_requires_active_references_and_explicit_permissions() -> None:
    actor, owner = _mapping_client(
        "insurance.tariff_mappings.read",
        "insurance.tariff_mappings.create",
        "insurance.tariff_mappings.update",
    )
    tariff, service = _references(actor)
    _, reader = _mapping_client("insurance.tariff_mappings.read")
    assert reader.get("/api/v1/insurance/tariff-mappings/").status_code == 200
    assert (
        reader.post(
            "/api/v1/insurance/tariff-mappings/",
            {"tariff_id": str(tariff.pk), "insurance_service_id": str(service.pk)},
            format="json",
        ).status_code
        == 403
    )

    tariff.is_active = False
    tariff.save(update_fields=("is_active",))
    rejected = owner.post(
        "/api/v1/insurance/tariff-mappings/",
        {"tariff_id": str(tariff.pk), "insurance_service_id": str(service.pk)},
        format="json",
    )
    assert rejected.status_code == 400
