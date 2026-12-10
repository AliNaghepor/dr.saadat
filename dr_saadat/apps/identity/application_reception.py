"""Reception limits are applied even if a second role grants broader permissions."""
from typing import Any

RECEPTION_ROLE_CODES = ("receptionist", "reception", "secretary")

RECEPTION_DENIED = {
    "treatments.insurance_only.read",
    "treatments.hidden.manage",
    "finance.patient_payment.history",
    "finance.reports",
    "treatments.update",
    "treatments.approve",
    "treatments.history.read",
    "treatments.insurance_only.create",
    "users.manage",
    "roles.manage",
    "settings.manage",
    "organizations.manage",
    "workforce.manage",
}


def is_reception(user: Any) -> bool:
    profile = getattr(user, "identity_profile", None)
    return bool(profile and not user.is_superuser and profile.roles.filter(
        is_active=True, code__in=RECEPTION_ROLE_CODES
    ).exists())
