from __future__ import annotations

import pytest
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.models import Permission
from django.db import IntegrityError, transaction

from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role

User = get_user_model()


def create_clinic_user(username: str = "staff", **kwargs):
    user = User.objects.create_user(
        username=username,
        password="Strong-test-password-123",
        **kwargs,
    )
    profile = IdentityProfile.objects.create(user=user)
    return user, profile


@pytest.mark.django_db
def test_standard_django_user_password_is_hashed() -> None:
    user, _ = create_clinic_user("doctor")
    assert user.password != "Strong-test-password-123"
    assert user.check_password("Strong-test-password-123")
    assert not user.check_password("wrong-password")


@pytest.mark.django_db
def test_profile_has_three_account_states() -> None:
    user, profile = create_clinic_user()
    assert profile.account_status == "active"

    profile.deactivate_account()
    user.refresh_from_db()
    profile.refresh_from_db()
    assert profile.account_status == "inactive"

    profile.activate_account()
    user.refresh_from_db()
    profile.refresh_from_db()
    assert profile.account_status == "active"

    profile.lock_account()
    profile.refresh_from_db()
    assert profile.account_status == "locked"
    assert profile.locked_at is not None


@pytest.mark.django_db
def test_locked_user_cannot_authenticate() -> None:
    user, profile = create_clinic_user("locked-user")
    profile.lock_account()

    assert (
        authenticate(
            username="locked-user",
            password="Strong-test-password-123",
        )
        is None
    )


@pytest.mark.django_db
def test_inactive_user_cannot_authenticate() -> None:
    user, profile = create_clinic_user("inactive-user")
    profile.deactivate_account()

    assert (
        authenticate(
            username="inactive-user",
            password="Strong-test-password-123",
        )
        is None
    )


@pytest.mark.django_db
def test_role_permissions_are_granted_by_auth_backend() -> None:
    user, profile = create_clinic_user("doctor")
    permission = PermissionCode.objects.get(code="patients.read")
    role = Role.objects.create(code="doctor", name="Doctor")
    role.permissions.add(permission)
    profile.roles.add(role)

    assert user.has_perm("patients.read")


@pytest.mark.django_db
def test_inactive_role_does_not_grant_permissions() -> None:
    user, profile = create_clinic_user("doctor")
    permission = PermissionCode.objects.get(code="patients.read")
    role = Role.objects.create(code="doctor", name="Doctor", is_active=False)
    role.permissions.add(permission)
    profile.roles.add(role)

    assert not user.has_perm("patients.read")


@pytest.mark.django_db
def test_inactive_permission_code_does_not_grant_permission() -> None:
    user, profile = create_clinic_user("inactive-permission")
    permission = PermissionCode.objects.get(code="patients.read")
    permission.is_active = False
    permission.save(update_fields=["is_active"])

    role = Role.objects.create(code="doctor", name="Doctor")
    role.permissions.add(permission)
    profile.roles.add(role)

    assert not user.has_perm("patients.read")


@pytest.mark.django_db
def test_domain_permission_is_not_exposed_under_django_app_label() -> None:
    user, profile = create_clinic_user("domain-permission")
    permission = PermissionCode.objects.get(code="patients.read")
    role = Role.objects.create(code="doctor", name="Doctor")
    role.permissions.add(permission)
    profile.roles.add(role)

    assert user.has_perm("patients.read")
    assert not user.has_perm("identity.patients.read")


@pytest.mark.django_db
def test_standard_django_model_permissions_still_work() -> None:
    user, _ = create_clinic_user("django-permission")
    permission = Permission.objects.get(
        content_type__app_label="auth",
        codename="change_user",
    )
    user.user_permissions.add(permission)

    assert user.has_perm("auth.change_user")


@pytest.mark.django_db
def test_superuser_keeps_standard_django_permissions() -> None:
    user = User.objects.create_superuser(
        username="clinic-superuser",
        password="Strong-test-password-123",
        email="admin@example.test",
    )

    assert user.has_perm("patients.read")
    assert user.has_perm("auth.change_user")
    assert user.has_perm("payments.refund")


@pytest.mark.django_db
def test_profile_is_one_to_one_with_user() -> None:
    user, _ = create_clinic_user("unique-profile")

    with pytest.raises(IntegrityError), transaction.atomic():
        IdentityProfile.objects.create(user=user)


@pytest.mark.django_db
def test_profile_lock_timestamp_is_cleared_when_unlocked() -> None:
    _, profile = create_clinic_user("lock-cycle")
    profile.lock_account()
    assert profile.locked_at is not None

    profile.is_locked = False
    profile.save(update_fields=["is_locked"])
    profile.refresh_from_db()
    assert profile.locked_at is None


@pytest.mark.django_db
def test_regular_user_without_profile_cannot_authenticate() -> None:
    User.objects.create_user(
        username="no-profile",
        password="Strong-test-password-123",
    )

    assert (
        authenticate(
            username="no-profile",
            password="Strong-test-password-123",
        )
        is None
    )


@pytest.mark.django_db
def test_superuser_without_profile_can_authenticate() -> None:
    User.objects.create_superuser(
        username="profileless-admin",
        password="Strong-test-password-123",
        email="admin@example.test",
    )

    authenticated = authenticate(
        username="profileless-admin",
        password="Strong-test-password-123",
    )
    assert authenticated is not None
