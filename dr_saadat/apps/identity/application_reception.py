"""Reception limits are applied even if a second role grants broader permissions."""
from typing import Any

RECEPTION_DENIED = {
    "treatments.insurance_only.read",
    "finance.patient_payment.history",
    "finance.reports",
}


def is_reception(user: Any) -> bool:
    profile = getattr(user, "identity_profile", None)
    return bool(profile and not user.is_superuser and profile.roles.filter(
        is_active=True, code__in=("receptionist", "reception", "secretary")
    ).exists())
