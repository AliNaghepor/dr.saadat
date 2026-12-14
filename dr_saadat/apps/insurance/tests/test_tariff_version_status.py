"""Regression tests for exact insurer/version catalogue status changes."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.db import close_old_connections
from rest_framework.test import APIClient

from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.insurance.application.tariff_version_commands import (
    InsuranceTariffVersionInvalid,
    change_insurance_tariff_version_status,
)
from dr_saadat.apps.insurance.models import InsuranceTariffItem, InsuranceTariffVersion, Insurer

STATUS_PERMISSION = "insurance.tariff_versions.change_status"


def _client(*grants: str) -> tuple[APIClient, Any]:
    user = get_user_model().objects.create_user(username=f"user-{grants[0]}")
    role = Role.objects.create(code=f"tariff-{user.pk}", name="Tariff operations")
    role.permissions.set(PermissionCode.objects.filter(code__in=grants))
    IdentityProfile.objects.create(user=user).roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    return client, user


def _version(
    insurer: Insurer, actor: Any, number: int, *, active: bool, items: int = 2
) -> InsuranceTariffVersion:
    version = InsuranceTariffVersion.objects.create(
        insurer=insurer, version_number=number, is_active=active, created_by=actor
    )
    InsuranceTariffItem.objects.bulk_create(
        [
            InsuranceTariffItem(
                tariff_version=version, code=f"CODE-{i}", description=f"Service {i}", price_rial=500
            )
            for i in range(items)
        ]
    )
    return version


def _path(insurer: Insurer, version: InsuranceTariffVersion) -> str:
    return f"/api/v1/insurance/insurers/{insurer.pk}/tariff-versions/{version.pk}/status/"


@pytest.mark.django_db
def test_version_activation_and_deactivation_are_exact_permissioned_and_audited() -> None:
    authorized, actor = _client(STATUS_PERMISSION)
    reader, _ = _client("insurance.tariff_versions.read", "insurance.tariff_versions.create")
    a = Insurer.objects.create(code="A", name="Insurer A", created_by=actor, updated_by=actor)
    b = Insurer.objects.create(code="B", name="Insurer B", created_by=actor, updated_by=actor)
    a1 = _version(a, actor, 1, active=False)
    a2 = _version(a, actor, 2, active=True, items=16)
    b2 = _version(b, actor, 2, active=True)
    before_items = list(a2.items.values_list("pk", "code", "description", "price_rial"))
    deactivate = {"is_active": False, "expected_affected_count": 16}

    assert reader.post(_path(a, a2), deactivate, format="json").status_code == 403
    assert authorized.post(_path(b, a2), deactivate, format="json").status_code == 404
    blocked = authorized.post(
        _path(a, a1), {"is_active": True, "expected_affected_count": 2}, format="json"
    )
    assert blocked.status_code == 409
    assert "نسخهٔ فعال دیگری" in str(blocked.data)
    assert not AuditEvent.objects.filter(action="insurance.tariff_version.activated").exists()

    response = authorized.post(_path(a, a2), deactivate, format="json")
    assert response.status_code == 200
    assert response.data["affected_count"] == 16
    assert response.data["version"]["is_active"] is False
    assert response.data["tracking_code"].startswith("INS-")
    event = AuditEvent.objects.get(tracking_code=response.data["tracking_code"])
    assert event.actor == actor
    assert event.object_id == str(a2.pk)
    assert event.before_data is not None and event.after_data is not None
    assert event.before_data["is_active"] is True
    assert event.after_data["is_active"] is False
    assert event.after_data["affected_count"] == 16

    replay = authorized.post(_path(a, a2), deactivate, format="json")
    assert replay.status_code == 409
    unchanged = authorized.post(
        _path(a, a2), {"is_active": False, "expected_affected_count": 0}, format="json"
    )
    assert unchanged.status_code == 200
    assert unchanged.data["tracking_code"] is None
    assert unchanged.data["affected_count"] == 0
    assert AuditEvent.objects.filter(object_id=str(a2.pk)).count() == 1

    activate = authorized.post(
        _path(a, a1), {"is_active": True, "expected_affected_count": 2}, format="json"
    )
    assert activate.status_code == 200
    assert activate.data["version"]["is_active"] is True
    assert activate.data["affected_count"] == 2

    a2.refresh_from_db()
    b2.refresh_from_db()
    assert a2.is_active is False and b2.is_active is True
    assert list(a2.items.values_list("pk", "code", "description", "price_rial")) == before_items
    detail_path = _path(a, a2).removesuffix("status/")
    assert reader.patch(detail_path, {"items": []}, format="json").status_code == 405


@pytest.mark.django_db
def test_inactive_insurer_is_not_activated() -> None:
    client, actor = _client(STATUS_PERMISSION)
    insurer = Insurer.objects.create(
        code="A", name="Inactive", is_active=False, created_by=actor, updated_by=actor
    )
    version = _version(insurer, actor, 1, active=False)
    res = client.post(
        _path(insurer, version), {"is_active": True, "expected_affected_count": 2}, format="json"
    )
    assert res.status_code == 409
    version.refresh_from_db()
    assert not version.is_active
    assert not AuditEvent.objects.filter(object_id=str(version.pk)).exists()


@pytest.mark.django_db(transaction=True)
def test_concurrent_activation_keeps_exactly_one_active_version_for_insurer() -> None:
    actor = get_user_model().objects.create_user(username="tariff-concurrency")
    insurer = Insurer.objects.create(code="A", name="Insurer A", created_by=actor, updated_by=actor)
    versions = [_version(insurer, actor, i, active=False) for i in (1, 2)]
    barrier = Barrier(2)

    def activate(version: InsuranceTariffVersion) -> str:
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            try:
                change_insurance_tariff_version_status(
                    insurer_id=insurer.pk,
                    version_id=version.pk,
                    is_active=True,
                    expected_affected_count=2,
                    actor=actor,
                )
            except InsuranceTariffVersionInvalid:
                return "blocked"
            return "activated"
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(activate, versions)) == ["activated", "blocked"]
    assert InsuranceTariffVersion.objects.filter(insurer=insurer, is_active=True).count() == 1
    assert AuditEvent.objects.filter(action="insurance.tariff_version.activated").count() == 1
