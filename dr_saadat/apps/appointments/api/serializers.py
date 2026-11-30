"""Strict appointment write contracts and read representations."""

from typing import Any

from rest_framework import serializers

from dr_saadat.apps.appointments.calendar import format_jalali_date, parse_jalali_date
from dr_saadat.apps.appointments.models import (
    Appointment,
    AppointmentHistory,
    AppointmentSchedulingPolicy,
)
from dr_saadat.apps.core.api.serializers import StrictSerializer
from dr_saadat.apps.workforce.application.doctors import get_doctor_summaries, get_doctor_summary


class JalaliDateInputField(serializers.Field):
    """Accept an official Jalali date string and store its Gregorian equivalent."""

    def to_internal_value(self, data: Any) -> Any:
        if not isinstance(data, str):
            raise serializers.ValidationError("Use Jalali date format YYYY-MM-DD.")
        try:
            return parse_jalali_date(data)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def to_representation(self, value: Any) -> str:
        return format_jalali_date(value)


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
    appointment_date = serializers.DateField(required=False)
    appointment_date_jalali = JalaliDateInputField(required=False, write_only=True)
    start_time = serializers.TimeField()
    duration_minutes = serializers.IntegerField(min_value=1, max_value=480, required=False)
    reason = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        jalali_date = attrs.pop("appointment_date_jalali", None)
        if jalali_date is not None:
            if "appointment_date" in attrs:
                raise serializers.ValidationError(
                    "Provide appointment_date or appointment_date_jalali, not both."
                )
            attrs["appointment_date"] = jalali_date
        if "appointment_date" not in attrs:
            raise serializers.ValidationError(
                {"appointment_date_jalali": "An appointment date is required."}
            )
        patient_id = attrs.get("patient_id")
        temporary_info = attrs.get("temporary_patient_info")
        if "duration_minutes" not in attrs:
            policy = AppointmentSchedulingPolicy.objects.filter(pk=1).first()
            attrs["duration_minutes"] = policy.default_duration_minutes if policy else 1
        if (patient_id is None) == (temporary_info is None):
            raise serializers.ValidationError(
                {"patient_id": "Provide exactly one of patient_id or temporary_patient_info."}
            )
        return attrs


class AppointmentUpdateSerializer(StrictSerializer):
    appointment_date = serializers.DateField(required=False)
    appointment_date_jalali = JalaliDateInputField(required=False, write_only=True)
    start_time = serializers.TimeField(required=False)
    duration_minutes = serializers.IntegerField(min_value=1, max_value=480, required=False)
    reason = serializers.CharField(required=False, allow_blank=True)
    status = serializers.ChoiceField(choices=Appointment.Status.choices, required=False)
    followup_status = serializers.ChoiceField(
        choices=Appointment.FollowupStatus.choices, required=False
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        jalali_date = attrs.pop("appointment_date_jalali", None)
        if jalali_date is not None:
            if "appointment_date" in attrs:
                raise serializers.ValidationError(
                    "Provide appointment_date or appointment_date_jalali, not both."
                )
            attrs["appointment_date"] = jalali_date
        if not attrs:
            raise serializers.ValidationError("At least one field must be provided.")
        if attrs.get("status") in {Appointment.Status.CANCELLED, Appointment.Status.RESCHEDULED}:
            raise serializers.ValidationError(
                {"status": "Use the dedicated cancellation or rescheduling workflow."}
            )
        return attrs


class AppointmentReadSerializer(serializers.ModelSerializer):
    doctor = serializers.SerializerMethodField()
    appointment_date_jalali = serializers.SerializerMethodField()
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
            "appointment_date_jalali",
            "start_time",
            "duration_minutes",
            "reason",
            "status",
            "followup_status",
            "created_by_id",
            "updated_by_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_appointment_date_jalali(self, obj: Appointment) -> str:
        return format_jalali_date(obj.appointment_date)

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
        ]
        read_only_fields = fields


def appointment_read_context(appointments: list[Appointment]) -> dict[str, Any]:
    return {"doctor_summaries": get_doctor_summaries({item.doctor_id for item in appointments})}
