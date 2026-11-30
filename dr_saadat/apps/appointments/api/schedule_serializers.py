"""Strict contracts for doctor schedules and scheduling policy."""

from typing import Any

from rest_framework import serializers

from dr_saadat.apps.appointments.models import (
    AppointmentSchedulingPolicy,
    DoctorScheduleException,
    DoctorWeeklySchedule,
)
from dr_saadat.apps.core.api.serializers import StrictSerializer
from dr_saadat.apps.core.domain.jalali import format_jalali_date, parse_jalali_date


class ScheduleIntervalSerializer(StrictSerializer):
    is_working = serializers.BooleanField(default=True)
    start_time = serializers.TimeField(required=False, allow_null=True)
    end_time = serializers.TimeField(required=False, allow_null=True)
    break_start = serializers.TimeField(required=False, allow_null=True)
    break_end = serializers.TimeField(required=False, allow_null=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        attrs.setdefault("start_time", None)
        attrs.setdefault("end_time", None)
        attrs.setdefault("break_start", None)
        attrs.setdefault("break_end", None)
        if not attrs["is_working"]:
            if any(
                attrs[field] is not None
                for field in ("start_time", "end_time", "break_start", "break_end")
            ):
                raise serializers.ValidationError(
                    "Closed days cannot include working or break times."
                )
            return attrs
        start, end = attrs["start_time"], attrs["end_time"]
        if start is None or end is None or start >= end:
            raise serializers.ValidationError(
                "Working days require start_time earlier than end_time."
            )
        break_start, break_end = attrs["break_start"], attrs["break_end"]
        if (break_start is None) != (break_end is None):
            raise serializers.ValidationError(
                "Both break_start and break_end must be provided together."
            )
        if break_start is not None:
            if break_end is None or not (start <= break_start < break_end <= end):
                raise serializers.ValidationError("The break must be fully inside working hours.")
        return attrs


class DoctorWeeklyDaySerializer(ScheduleIntervalSerializer):
    weekday = serializers.IntegerField(min_value=0, max_value=6)


class DoctorWeeklyScheduleReplaceSerializer(StrictSerializer):
    days = DoctorWeeklyDaySerializer(many=True)

    def validate_days(self, value: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if len(value) != 7:
            raise serializers.ValidationError("Provide exactly seven weekday entries.")
        weekdays = [item["weekday"] for item in value]
        if sorted(weekdays) != list(range(7)):
            raise serializers.ValidationError("Provide exactly one entry for every weekday (0-6).")
        return value


class DoctorWeeklyScheduleReadSerializer(serializers.ModelSerializer):
    updated_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = DoctorWeeklySchedule
        fields = [
            "id",
            "doctor_id",
            "weekday",
            "is_working",
            "start_time",
            "end_time",
            "break_start",
            "break_end",
            "updated_by_id",
            "updated_at",
        ]
        read_only_fields = fields


class DoctorScheduleExceptionSerializer(ScheduleIntervalSerializer):
    is_working = serializers.BooleanField(default=False)
    exception_date = serializers.DateField(required=False)
    exception_date_jalali = serializers.CharField(required=False, max_length=10)
    reason = serializers.CharField(max_length=250, required=False, allow_blank=True, default="")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        jalali_value = attrs.pop("exception_date_jalali", None)
        if jalali_value is not None:
            if "exception_date" in attrs:
                raise serializers.ValidationError(
                    {"exception_date": "Provide either Gregorian or Jalali date, not both."}
                )
            try:
                attrs["exception_date"] = parse_jalali_date(jalali_value)
            except ValueError as exc:
                raise serializers.ValidationError(
                    {"exception_date_jalali": "Enter a valid Jalali date."}
                ) from exc
        elif "exception_date" not in attrs:
            raise serializers.ValidationError(
                {"exception_date": "Provide exception_date or exception_date_jalali."}
            )
        try:
            format_jalali_date(attrs["exception_date"])
        except ValueError as exc:
            raise serializers.ValidationError(
                {"exception_date": "Date is outside the supported calendar range."}
            ) from exc
        return super().validate(attrs)


class DoctorScheduleExceptionReadSerializer(serializers.ModelSerializer):
    exception_date_jalali = serializers.SerializerMethodField()
    created_by_id = serializers.IntegerField(read_only=True)
    updated_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = DoctorScheduleException
        fields = [
            "id",
            "doctor_id",
            "exception_date",
            "exception_date_jalali",
            "is_working",
            "start_time",
            "end_time",
            "break_start",
            "break_end",
            "reason",
            "created_by_id",
            "updated_by_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_exception_date_jalali(self, obj: DoctorScheduleException) -> str | None:
        try:
            return format_jalali_date(obj.exception_date)
        except ValueError:
            return None


class AppointmentSchedulingPolicySerializer(StrictSerializer):
    allow_outside_working_hours = serializers.BooleanField(required=False)
    allow_on_non_working_days = serializers.BooleanField(required=False)
    default_duration_minutes = serializers.IntegerField(min_value=1, max_value=480, required=False)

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
            "allow_outside_working_hours",
            "allow_on_non_working_days",
            "default_duration_minutes",
            "updated_by_id",
            "updated_at",
        ]
        read_only_fields = fields
