"""Security and contract tests for identity administration APIs."""

from django.contrib.auth import get_user_model
import pytest
from rest_framework.test import APIClient

from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role

User = get_user_model()
BASE = "/api/v1/admin/identity/"


def _manager(*permissions: str) -> tuple[object, APIClient]:
    user = User.objects.create_user(username="manager", password="Strong-test-password-123")
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(code="test_manager", name="Test manager")
    role.permissions.set(PermissionCode.objects.filter(code__in=permissions))
    profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    return user, client


@pytest.mark.django_db
def test_user_management_requires_explicit_permission() -> None:
    user = User.objects.create_user(username="ordinary", password="Strong-test-password-123")
    IdentityProfile.objects.create(user=user)
    client = APIClient()
    client.force_authenticate(user=user)

    response = client.get(f"{BASE}users/")

    assert response.status_code == 403


@pytest.mark.django_db
def test_user_creation_hashes_password_and_creates_identity_profile() -> None:
    _, client = _manager("users.manage")

    response = client.post(
        f"{BASE}users/",
        {
            "username": "new_staff",
            "first_name": "New",
            "last_name": "Staff",
            "password": "Another-Strong-password-456",
        },
        format="json",
    )

    assert response.status_code == 201
    created = User.objects.get(username="new_staff")
    assert created.check_password("Another-Strong-password-456")
    assert created.password != "Another-Strong-password-456"
    created_profile = IdentityProfile.objects.get(user=created)
    assert created_profile.must_change_password is True
    assert response.data["is_active"] is True
    assert response.data["must_change_password"] is True


@pytest.mark.django_db
def test_user_creation_rejects_privileged_fields() -> None:
    _, client = _manager("users.manage")

    response = client.post(
        f"{BASE}users/",
        {
            "username": "attacker",
            "password": "Another-Strong-password-456",
            "is_superuser": True,
        },
        format="json",
    )

    assert response.status_code == 400
    assert not User.objects.filter(username="attacker").exists()


@pytest.mark.django_db
def test_role_management_and_permission_assignment() -> None:
    _, client = _manager("roles.manage", "patients.read")
    permission = PermissionCode.objects.get(code="patients.read")

    created = client.post(
        f"{BASE}roles/",
        {
            "code": "reception",
            "name": "Reception",
            "permission_ids": [permission.pk],
        },
        format="json",
    )

    assert created.status_code == 201
    role_id = created.data["id"]
    assert created.data["permissions"] == ["patients.read"]

    updated = client.patch(
        f"{BASE}roles/{role_id}/",
        {"name": "Front desk"},
        format="json",
    )

    assert updated.status_code == 200
    assert updated.data["name"] == "Front desk"


@pytest.mark.django_db
def test_user_roles_can_only_be_assigned_with_role_permission() -> None:
    _, client = _manager("users.manage")
    target = User.objects.create_user(username="staff", password="Strong-test-password-123")
    IdentityProfile.objects.create(user=target)
    role = Role.objects.create(code="reception", name="Reception")

    response = client.put(
        f"{BASE}users/{target.pk}/roles/",
        {"role_ids": [role.pk]},
        format="json",
    )

    assert response.status_code == 403
    assert not target.identity_profile.roles.exists()


@pytest.mark.django_db
def test_role_manager_can_assign_active_role_to_user() -> None:
    _, client = _manager("roles.manage")
    target = User.objects.create_user(username="staff", password="Strong-test-password-123")
    profile = IdentityProfile.objects.create(user=target)
    role = Role.objects.create(code="reception", name="Reception")

    response = client.put(
        f"{BASE}users/{target.pk}/roles/",
        {"role_ids": [role.pk]},
        format="json",
    )

    assert response.status_code == 200
    assert list(profile.roles.values_list("code", flat=True)) == ["reception"]


@pytest.mark.django_db
def test_user_cannot_deactivate_own_account() -> None:
    manager, client = _manager("users.manage")

    response = client.post(f"{BASE}users/{manager.pk}/deactivate/", {}, format="json")

    assert response.status_code == 400


@pytest.mark.django_db
def test_user_status_change_revokes_existing_session_access() -> None:
    manager, client = _manager("users.manage")
    target = User.objects.create_user(username="staff", password="Strong-test-password-123")
    IdentityProfile.objects.create(user=target)
    target_client = APIClient()
    target_client.force_login(target)

    response = client.post(f"{BASE}users/{target.pk}/lock/", {}, format="json")

    assert response.status_code == 200
    assert target_client.get("/api/v1/auth/me/").status_code == 401
    assert manager.is_active


@pytest.mark.django_db
def test_admin_password_reset_uses_django_password_validators() -> None:
    _, client = _manager("users.manage")
    target = User.objects.create_user(username="staff", password="Strong-test-password-123")
    IdentityProfile.objects.create(user=target)

    response = client.post(
        f"{BASE}users/{target.pk}/password/",
        {"password": "12345678"},
        format="json",
    )

    assert response.status_code == 400
    target.refresh_from_db()
    assert target.check_password("Strong-test-password-123")


@pytest.mark.django_db
def test_role_manager_cannot_grant_permissions_they_do_not_hold() -> None:
    _, client = _manager("roles.manage")
    privileged_permission = PermissionCode.objects.get(code="users.manage")

    response = client.post(
        f"{BASE}roles/",
        {
            "code": "privilege_escalation",
            "name": "Privilege escalation",
            "permission_ids": [privileged_permission.pk],
        },
        format="json",
    )

    assert response.status_code == 403
    assert not Role.objects.filter(code="privilege_escalation").exists()


@pytest.mark.django_db
def test_role_manager_cannot_escalate_own_role() -> None:
    manager, client = _manager("roles.manage")
    privileged_permission = PermissionCode.objects.get(code="users.manage")
    role = manager.identity_profile.roles.get(code="test_manager")

    response = client.patch(
        f"{BASE}roles/{role.pk}/",
        {"permission_ids": [privileged_permission.pk]},
        format="json",
    )

    assert response.status_code == 403
    assert not role.permissions.filter(code="users.manage").exists()


@pytest.mark.django_db
def test_admin_password_reset_requires_password_change_on_existing_session() -> None:
    _, admin_client = _manager("users.manage")
    target = User.objects.create_user(username="staff", password="Strong-test-password-123")
    IdentityProfile.objects.create(user=target)
    target_client = APIClient()
    target_client.force_login(target)

    reset = admin_client.post(
        f"{BASE}users/{target.pk}/password/",
        {"password": "Replacement-Strong-password-789"},
        format="json",
    )

    assert reset.status_code == 204
    # Password reset invalidates existing sessions; the user must sign in again.
    assert target_client.get("/api/v1/auth/me/").status_code == 401

    assert target_client.login(
        username="staff",
        password="Replacement-Strong-password-789",
    )
    identity = target_client.get("/api/v1/auth/me/")
    assert identity.status_code == 200
    assert identity.data["must_change_password"] is True
    assert target_client.get("/api/v1/auth/permissions/").status_code == 403
    target.refresh_from_db()
    assert target.check_password("Replacement-Strong-password-789")
    assert target.identity_profile.must_change_password is True


@pytest.mark.django_db
def test_role_manager_cannot_reactivate_role_with_unheld_permissions() -> None:
    manager, client = _manager("roles.manage")
    target = User.objects.create_user(
        username="privileged_target", password="Strong-test-password-123"
    )
    target_profile = IdentityProfile.objects.create(user=target)
    privileged_permission = PermissionCode.objects.get(code="users.manage")
    privileged_role = Role.objects.create(
        code="temporarily_disabled_admin",
        name="Temporarily disabled admin",
        is_active=False,
    )
    privileged_role.permissions.add(privileged_permission)
    target_profile.roles.add(privileged_role)

    response = client.patch(
        f"{BASE}roles/{privileged_role.pk}/",
        {"is_active": True},
        format="json",
    )

    assert response.status_code == 403
    privileged_role.refresh_from_db()
    assert privileged_role.is_active is False
    assert not target.has_perm("users.manage")
    assert manager.has_perm("roles.manage")
