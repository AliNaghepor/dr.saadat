from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.core.exceptions import ValidationError


def validate_clinic_timezone(value: str) -> None:
    """Accept only valid IANA timezone identifiers."""
    try:
        ZoneInfo(value)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise ValidationError("Enter a valid IANA timezone identifier.") from exc
