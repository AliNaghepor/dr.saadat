"""Read and lock contracts for active clinic staff identities."""

from django.contrib.auth import get_user_model

from dr_saadat.apps.identity.models import IdentityProfile


def is_active_staff_user(user_id: int) -> bool:
    """Return whether a user has an active, unlocked clinic identity profile."""
    return IdentityProfile.objects.filter(
        user_id=user_id,
        is_locked=False,
        user__is_active=True,
    ).exists()


def lock_active_staff_user(user_id: int) -> bool:
    """Lock the user and identity profile in the same order as account lifecycle commands."""
    user_model = get_user_model()
    user = user_model.objects.select_for_update().filter(pk=user_id, is_active=True).first()
    if user is None:
        return False
    profile = (
        IdentityProfile.objects.select_for_update()
        .filter(user_id=user_id, is_locked=False)
        .first()
    )
    return profile is not None
