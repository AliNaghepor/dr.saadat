from typing import Any

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role

User = get_user_model()


def _account(username: str, codes: list[str]) -> Any:
    user = User.objects.create_user(username=username, password="Original-test-pass-123")
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(code=username, name=username)
    permissions = PermissionCode.objects.filter(code__in=codes)
    assert permissions.count() == len(codes)
    role.permissions.set(permissions)
    profile.roles.add(role)
    return user


@pytest.mark.django_db
def test_delegated_user_manager_cannot_reset_privileged_account() -> None:
    actor = _account("delegated_admin", ["users.manage"])
    target = _account("privileged_user", ["users.manage", "roles.manage"])
    client = APIClient()
    client.force_authenticate(user=actor)
    path = f"/api/v1/admin/identity/users/{target.pk}/password/"
    response = client.post(path, {"password": "Replacement-test-pass-123"}, format="json")
    assert response.status_code == 403
    assert response.data["error"]["details"][0]["code"] == "target_scope"
    target.refresh_from_db()
    assert target.check_password("Original-test-pass-123")
    assert not target.identity_profile.must_change_password


@pytest.mark.django_db
def test_user_manager_can_reset_password_for_lower_privilege_account() -> None:
    actor = _account("delegated_reset", ["users.manage", "patients.read"])
    target = _account("reset_target", ["patients.read"])
    client = APIClient()
    client.force_authenticate(user=actor)
    response = client.post(
        f"/api/v1/admin/identity/users/{target.pk}/password/",
        {"password": "Replacement-test-pass-123"},
        format="json",
    )
    assert response.status_code == 204
    target.refresh_from_db()
    assert target.check_password("Replacement-test-pass-123")
    assert target.identity_profile.must_change_password


@pytest.mark.django_db
def test_roles_manager_cannot_strip_own_role_or_edit_base_manager_role() -> None:
    actor = _account("roles_admin", ["roles.manage"])
    role = actor.identity_profile.roles.get()
    client = APIClient()
    client.force_authenticate(user=actor)
    response = client.put(
        f"/api/v1/admin/identity/users/{actor.pk}/roles/",
        {"role_ids": []},
        format="json",
    )
    assert response.status_code == 403
    response = client.patch(
        f"/api/v1/admin/identity/roles/{role.pk}/",
        {"permission_ids": []},
        format="json",
    )
    assert response.status_code == 403
    assert role.permissions.filter(code="roles.manage").exists()
    manager, _ = Role.objects.get_or_create(code="manager", defaults={"name": "Manager"})
    response = client.patch(
        f"/api/v1/admin/identity/roles/{manager.pk}/",
        {"is_active": False},
        format="json",
    )
    assert response.status_code == 403
    manager.refresh_from_db()
    assert manager.is_active


@pytest.mark.django_db
def test_disabling_assigned_reception_role_cannot_remove_restrictions() -> None:
    actor = _account("role_boundary_admin", ["roles.manage"])
    target = _account("restricted_target", ["finance.cashbox.view"])
    reception, _ = Role.objects.get_or_create(code="receptionist", defaults={"name": "Reception"})
    reception.permissions.clear()
    target.identity_profile.roles.add(reception)
    assert not target.has_perm("finance.cashbox.view")
    client = APIClient()
    client.force_authenticate(user=actor)
    response = client.patch(
        f"/api/v1/admin/identity/roles/{reception.pk}/",
        {"is_active": False},
        format="json",
    )
    assert response.status_code == 403
    reception.refresh_from_db()
    assert reception.is_active
    target = User.objects.get(pk=target.pk)
    assert not target.has_perm("finance.cashbox.view")


@pytest.mark.django_db
def test_reactivating_reception_role_cannot_disable_manager_access() -> None:
    actor = User.objects.create_superuser(username="role_boundary_owner")
    target = _account("manager_with_inactive_role", ["patients.read"])
    manager, _ = Role.objects.get_or_create(code="manager", defaults={"name": "Manager"})
    reception, _ = Role.objects.get_or_create(code="receptionist", defaults={"name": "Reception"})
    reception.is_active = False
    reception.save(update_fields=["is_active"])
    target.identity_profile.roles.add(manager, reception)
    client = APIClient()
    client.force_authenticate(user=actor)
    response = client.patch(
        f"/api/v1/admin/identity/roles/{reception.pk}/",
        {"is_active": True},
        format="json",
    )
    assert response.status_code == 403
    reception.refresh_from_db()
    assert not reception.is_active
