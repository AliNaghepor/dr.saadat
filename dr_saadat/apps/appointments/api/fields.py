"""Reusable minute-precision time field for appointment scheduling APIs."""

from typing import Any

from rest_framework import serializers


class MinutePrecisionTimeField(serializers.TimeField):
    """Reject seconds and fractional seconds; scheduling uses HH:MM precision."""

    def to_internal_value(self, value: Any) -> Any:
        parsed = super().to_internal_value(value)
        if parsed.second != 0 or parsed.microsecond != 0:
            raise serializers.ValidationError(
                "Scheduling times must use HH:MM minute precision."
            )
        return parsed
