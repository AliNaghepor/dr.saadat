"""Read and lock contracts for active clinic staff identities."""

from django.contrib.auth import get_user_model

from dr_saadat.apps.identity.models import IdentityProfile


def is_active_staff_user(user_id: int) -> bool:
    """Return whether a user has an active, unlocked clinic identity profile."""
    user_model = get_user_model()
    return IdentityProfile.objects.filter(
        user_id=user_id,
        is_locked=False,
        user__is_active=True,
    ).exists()


def lock_active_staff_user(user_id: int) -> bool:
    """Lock the user and identity profile in the same order as account lifecycle commands."""
    user_model = get_user_model()
    if not user_model.objects.select_for_update().filter(pk=user_id, is_active=True).exists():
        return False
    return (
        IdentityProfile.objects.select_for_update()
        .filter(user_id=user_id, is_locked=False)
        .exists()
    )
