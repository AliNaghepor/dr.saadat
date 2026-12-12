"""Request and response contracts for clinic-wide appointment policy."""

from typing import Any

from rest_framework import serializers

from dr_saadat.apps.appointments.constants import (
    MAX_APPOINTMENT_DURATION_MINUTES,
    MIN_APPOINTMENT_DURATION_MINUTES,
)
from dr_saadat.apps.appointments.models import AppointmentSchedulingPolicy
from dr_saadat.apps.core.api.serializers import StrictSerializer


class AppointmentSchedulingPolicySerializer(StrictSerializer):
    allow_on_non_working_days = serializers.BooleanField(required=False)
    default_duration_minutes = serializers.IntegerField(
        min_value=MIN_APPOINTMENT_DURATION_MINUTES,
        max_value=MAX_APPOINTMENT_DURATION_MINUTES,
        required=False,
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if not attrs:
            raise serializers.ValidationError("At least one policy field must be provided.")
        return attrs


class AppointmentSchedulingPolicyReadSerializer(serializers.ModelSerializer):
    updated_by_id = serializers.IntegerField(read_only=True, allow_null=True)
    updated_at = serializers.DateTimeField(read_only=True, allow_null=True)

    class Meta:
        model = AppointmentSchedulingPolicy
        fields = [
            "allow_on_non_working_days",
            "default_duration_minutes",
            "updated_by_id",
            "updated_at",
        ]
        read_only_fields = fields
