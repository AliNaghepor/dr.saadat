from typing import Any
from unittest.mock import patch

import pytest

from django.contrib.auth import get_user_model
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from dr_saadat.apps.identity.infrastructure.authentication import (
    ClinicModelBackend,
    ClinicSessionAuthentication,
)
from dr_saadat.apps.identity.models import IdentityProfile

User = get_user_model()


def _request_for_user(user: Any) -> Request:
    request = APIRequestFactory().get("/api/v1/protected/")
    request.user = user
    return Request(request)


@pytest.mark.django_db
def test_existing_session_is_rejected_after_account_is_locked() -> None:
    user = User.objects.create_user(
        username="locked-session",
        password="Strong-test-password-123",
    )
    IdentityProfile.objects.create(user=user, is_locked=True)

    with patch.object(ClinicSessionAuthentication, "enforce_csrf"):
        with pytest.raises(AuthenticationFailed, match="Invalid session authentication"):
            ClinicSessionAuthentication().authenticate(_request_for_user(user))


@pytest.mark.django_db
def test_session_authentication_requires_profile_for_regular_users() -> None:
    user = User.objects.create_user(
        username="missing-profile",
        password="Strong-test-password-123",
    )

    with patch.object(ClinicSessionAuthentication, "enforce_csrf"):
        with pytest.raises(AuthenticationFailed, match="Invalid session authentication"):
            ClinicSessionAuthentication().authenticate(_request_for_user(user))


@pytest.mark.django_db
def test_session_authentication_allows_superuser_without_profile() -> None:
    user = User.objects.create_superuser(
        username="profileless-superuser",
        password="Strong-test-password-123",
        email="admin@example.test",
    )

    with patch.object(ClinicSessionAuthentication, "enforce_csrf"):
        assert ClinicSessionAuthentication().authenticate(_request_for_user(user)) == (user, None)


@pytest.mark.django_db
def test_locked_user_cannot_use_domain_permissions() -> None:
    user = User.objects.create_user(
        username="locked-permissions",
        password="Strong-test-password-123",
    )
    IdentityProfile.objects.create(user=user, is_locked=True)

    assert not ClinicModelBackend().has_perm(user, "patients.read")


@pytest.mark.django_db
def test_session_authentication_restricts_accounts_requiring_password_change() -> None:
    user = User.objects.create_user(
        username="password-change-required",
        password="Temporary-Strong-123",
    )
    IdentityProfile.objects.create(user=user, must_change_password=True)

    with patch.object(ClinicSessionAuthentication, "enforce_csrf"):
        with pytest.raises(PermissionDenied, match="must change your password"):
            ClinicSessionAuthentication().authenticate(_request_for_user(user))
