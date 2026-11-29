from typing import Any

from django.contrib.auth.backends import ModelBackend
from django.db import models

from dr_saadat.apps.identity.models import IdentityProfile


class ClinicModelBackend(ModelBackend):
    """Django authentication backend with clinic role permissions."""

    def user_can_authenticate(self, user: Any) -> bool:
        if not super().user_can_authenticate(user):
            return False

        try:
            return not user.identity_profile.is_locked
        except IdentityProfile.DoesNotExist:
            return bool(user.is_superuser)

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

        domain_permissions = profile.roles.filter(
            is_active=True,
            permissions__is_active=True,
        ).values_list("permissions__code", flat=True)

        permissions.update(code for code in domain_permissions if code)
        return permissions
