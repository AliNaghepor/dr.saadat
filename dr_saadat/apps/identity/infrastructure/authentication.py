from typing import Any

from django.contrib.auth.backends import ModelBackend
from django.db import models
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework.request import Request

from dr_saadat.apps.identity.application_reception import RECEPTION_DENIED, is_reception
from dr_saadat.apps.identity.models import IdentityProfile


def user_can_access_clinic(user: Any) -> bool:
    """Return whether a user is currently allowed to access the clinic API."""
    if not getattr(user, "is_active", False):
        return False

    try:
        return not user.identity_profile.is_locked
    except IdentityProfile.DoesNotExist:
        return bool(user.is_superuser)


class ClinicModelBackend(ModelBackend):
    """Django authentication backend with clinic role permissions."""

    def user_can_authenticate(self, user: Any) -> bool:
        return super().user_can_authenticate(user) and user_can_access_clinic(user)

    def has_perm(
        self,
        user_obj: Any,
        perm: str,
        obj: models.Model | None = None,
    ) -> bool:
        if not self.user_can_authenticate(user_obj):
            return False
        if perm in RECEPTION_DENIED and is_reception(user_obj):
            return False
        return super().has_perm(user_obj, perm, obj=obj)

    def get_group_permissions(
        self,
        user_obj: Any,
        obj: models.Model | None = None,
    ) -> set[str]:
        permissions = set(super().get_group_permissions(user_obj, obj=obj))

        if (
            not getattr(user_obj, "is_active", False)
            or getattr(user_obj, "is_anonymous", True)
            or obj is not None
        ):
            return permissions

        try:
            profile = user_obj.identity_profile
        except IdentityProfile.DoesNotExist:
            return permissions

        if profile.is_locked:
            return permissions

        domain_permissions = profile.roles.filter(
            is_active=True,
            permissions__is_active=True,
        ).values_list("permissions__code", flat=True)

        permissions.update(code for code in domain_permissions if code)
        if is_reception(user_obj):
            permissions.difference_update(RECEPTION_DENIED)
        return permissions


class ClinicSessionAuthentication(SessionAuthentication):
    """Session authentication that rechecks clinic account status on every request."""

    def authenticate(self, request: Request) -> tuple[Any, Any] | None:
        authenticated = super().authenticate(request)
        if authenticated is None:
            return None

        user, auth = authenticated
        if not user_can_access_clinic(user):
            raise AuthenticationFailed("Invalid session authentication.")

        try:
            profile = user.identity_profile
        except IdentityProfile.DoesNotExist:
            profile = None

        allowed_during_password_change = {
            "/api/v1/auth/me/",
            "/api/v1/auth/logout/",
            "/api/v1/auth/password/change/",
        }
        if (
            profile is not None
            and profile.must_change_password
            and request.path_info not in allowed_during_password_change
        ):
            raise PermissionDenied("You must change your password before using the clinic API.")

        return user, auth
