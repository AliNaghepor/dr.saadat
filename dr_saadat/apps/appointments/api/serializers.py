"""Strict appointment write contracts and read representations."""

from typing import Any

from rest_framework import serializers

from dr_saadat.apps.appointments.constants import (
    DEFAULT_APPOINTMENT_DURATION_MINUTES,
    MAX_APPOINTMENT_DURATION_MINUTES,
    MIN_APPOINTMENT_DURATION_MINUTES,
)
from dr_saadat.apps.appointments.models import (
    Appointment,
    AppointmentHistory,
    AppointmentSchedulingPolicy,
)
from dr_saadat.apps.core.api.serializers import StrictSerializer
from dr_saadat.apps.workforce.application.doctors import get_doctor_summaries, get_doctor_summary


class AppointmentMinuteTimeField(serializers.TimeField):
    """A time field whose precision is exactly one minute."""

    def to_internal_value(self, value: Any) -> Any:
        parsed = super().to_internal_value(value)
        if parsed.second != 0 or parsed.microsecond != 0:
            raise serializers.ValidationError(
                "Appointment start times must use HH:MM minute precision."
            )
        return parsed


class TemporaryPatientInfoSerializer(StrictSerializer):
    first_name = serializers.CharField(max_length=100)
    last_name = serializers.CharField(max_length=100)
    mobile = serializers.CharField(max_length=20, required=False, allow_blank=True)
    landline = serializers.CharField(max_length=20, required=False, allow_blank=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        attrs["first_name"] = attrs["first_name"].strip()
        attrs["last_name"] = attrs["last_name"].strip()
        if not attrs["first_name"] or not attrs["last_name"]:
            raise serializers.ValidationError("First and last name are required.")
        for field in ("mobile", "landline"):
            attrs[field] = attrs.get(field, "").strip()
        return attrs


class AppointmentCreateSerializer(StrictSerializer):
    patient_id = serializers.UUIDField(required=False, allow_null=True)
    temporary_patient_info = TemporaryPatientInfoSerializer(required=False)
    doctor_id = serializers.UUIDField()
    appointment_date = serializers.DateField()
    start_time = AppointmentMinuteTimeField()
    duration_minutes = serializers.IntegerField(
        min_value=MIN_APPOINTMENT_DURATION_MINUTES,
        max_value=MAX_APPOINTMENT_DURATION_MINUTES,
        required=False,
    )
    reason = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        patient_id = attrs.get("patient_id")
        temporary_info = attrs.get("temporary_patient_info")
        if "duration_minutes" not in attrs:
            policy = AppointmentSchedulingPolicy.objects.filter(pk=1).first()
            attrs["duration_minutes"] = (
                policy.default_duration_minutes if policy else DEFAULT_APPOINTMENT_DURATION_MINUTES
            )
        if (patient_id is None) == (temporary_info is None):
            raise serializers.ValidationError(
                {"patient_id": "Provide exactly one of patient_id or temporary_patient_info."}
            )
        return attrs


class AppointmentUpdateSerializer(StrictSerializer):
    reason = serializers.CharField(required=False, allow_blank=True)
    status = serializers.ChoiceField(choices=Appointment.Status.choices, required=False)
    followup_status = serializers.ChoiceField(
        choices=Appointment.FollowupStatus.choices, required=False
    )
    followup_note = serializers.CharField(required=False, allow_blank=True, max_length=250)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if not attrs:
            raise serializers.ValidationError("At least one field must be provided.")
        if attrs.get("status") in {Appointment.Status.CANCELLED, Appointment.Status.RESCHEDULED}:
            raise serializers.ValidationError(
                {"status": "Use the dedicated cancellation or rescheduling workflow."}
            )
        return attrs


class AppointmentRescheduleSerializer(StrictSerializer):
    appointment_date = serializers.DateField()
    start_time = AppointmentMinuteTimeField()
    doctor_id = serializers.UUIDField(required=False)
    duration_minutes = serializers.IntegerField(
        min_value=MIN_APPOINTMENT_DURATION_MINUTES,
        max_value=MAX_APPOINTMENT_DURATION_MINUTES,
        required=False,
    )
    reason = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    note = serializers.CharField(required=False, allow_blank=True, max_length=250)


class AppointmentPatientLinkSerializer(StrictSerializer):
    patient_id = serializers.UUIDField()
    note = serializers.CharField(required=False, allow_blank=True, max_length=250)


class AppointmentReadSerializer(serializers.ModelSerializer):
    doctor = serializers.SerializerMethodField()
    rescheduled_to_id = serializers.UUIDField(read_only=True, allow_null=True)
    created_by_id = serializers.IntegerField(read_only=True)
    updated_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Appointment
        fields = [
            "id",
            "appointment_number",
            "patient_id",
            "temporary_patient_info",
            "doctor_id",
            "doctor",
            "appointment_date",
            "start_time",
            "duration_minutes",
            "reason",
            "status",
            "followup_status",
            "rescheduled_to_id",
            "created_by_id",
            "updated_by_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_doctor(self, obj: Appointment) -> dict[str, str] | None:
        summaries = self.context.get("doctor_summaries", {})
        return summaries.get(str(obj.doctor_id)) or get_doctor_summary(obj.doctor_id)


class AppointmentHistorySerializer(serializers.ModelSerializer):
    changed_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = AppointmentHistory
        fields = [
            "id",
            "change_type",
            "old_value",
            "new_value",
            "changed_by_id",
            "changed_at",
            "note",
            "temporary_patient_snapshot",
        ]
        read_only_fields = fields


def appointment_read_context(appointments: list[Appointment]) -> dict[str, Any]:
    return {"doctor_summaries": get_doctor_summaries({item.doctor_id for item in appointments})}
