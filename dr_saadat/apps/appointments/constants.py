"""Canonical appointment duration and minute-precision rules."""

from datetime import time

from django.core.exceptions import ValidationError

DEFAULT_APPOINTMENT_DURATION_MINUTES = 1
MIN_APPOINTMENT_DURATION_MINUTES = 1
MAX_APPOINTMENT_DURATION_MINUTES = 480


def validate_appointment_minute_precision(value: time) -> None:
    """Reject appointment start times that are more precise than one minute."""
    if value.second != 0 or value.microsecond != 0:
        raise ValidationError("Appointment start times must use whole-minute precision.")
