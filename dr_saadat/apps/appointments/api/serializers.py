"""Strict appointment write contracts and read representations."""

from typing import Any

from django.contrib.auth import get_user_model
from django.db.models import F, OuterRef, Subquery
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from dr_saadat.apps.appointments.api.fields import MinutePrecisionTimeField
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
from dr_saadat.apps.patients.application.appointment_references import (
    get_appointment_patient_summaries,
)
from dr_saadat.apps.patients.domain.normalization import (
    is_valid_iranian_national_id,
    normalize_digits,
)
from dr_saadat.apps.workforce.application.doctors import get_doctor_summaries, get_doctor_summary


class TemporaryPatientInfoSerializer(StrictSerializer):
    first_name = serializers.CharField(max_length=100)
    last_name = serializers.CharField(max_length=100)
    mobile = serializers.CharField(max_length=20, required=False, allow_blank=True)
    landline = serializers.CharField(max_length=20, required=False, allow_blank=True)
    national_id = serializers.CharField(max_length=10, required=False, allow_blank=True)
    alternate_identifier = serializers.CharField(max_length=64, required=False, allow_blank=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        attrs["first_name"] = attrs["first_name"].strip()
        attrs["last_name"] = attrs["last_name"].strip()
        if not attrs["first_name"] or not attrs["last_name"]:
            raise serializers.ValidationError("First and last name are required.")
        for field in ("mobile", "landline"):
            attrs[field] = attrs.get(field, "").strip()
        national_id = normalize_digits(attrs.get("national_id", "").strip())
        alternate_id = attrs.get("alternate_identifier", "").strip()
        if bool(national_id) == bool(alternate_id):
            raise serializers.ValidationError(
                {"alternate_identifier": "فقط یکی از کد ملی و شناسه اتباع را وارد کنید."}
            )
        if national_id and not is_valid_iranian_national_id(national_id):
            raise serializers.ValidationError(
                {"national_id": "کد ملی باید ۱۰ رقمی و دارای رقم کنترل معتبر باشد."}
            )
        attrs["national_id"] = national_id
        attrs["alternate_identifier"] = alternate_id
        return attrs


class AppointmentCreateSerializer(StrictSerializer):
    patient_id = serializers.UUIDField(required=False, allow_null=True)
    temporary_patient_info = TemporaryPatientInfoSerializer(required=False)
    doctor_id = serializers.UUIDField()
    appointment_date = serializers.DateField()
    start_time = MinutePrecisionTimeField()
    duration_minutes = serializers.IntegerField(
        min_value=MIN_APPOINTMENT_DURATION_MINUTES,
        max_value=MAX_APPOINTMENT_DURATION_MINUTES,
        required=False,
    )
    reason = serializers.CharField(required=False, allow_blank=True, default="")
    followup_status = serializers.ChoiceField(
        choices=Appointment.FollowupStatus.choices, required=False
    )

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
    start_time = MinutePrecisionTimeField()
    doctor_id = serializers.UUIDField(required=False)
    duration_minutes = serializers.IntegerField(
        min_value=MIN_APPOINTMENT_DURATION_MINUTES,
        max_value=MAX_APPOINTMENT_DURATION_MINUTES,
        required=False,
    )
    reason = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    note = serializers.CharField(required=False, allow_blank=True, max_length=250)


class AppointmentCancelSerializer(StrictSerializer):
    reason = serializers.CharField(required=False, allow_blank=False, max_length=250)


class AppointmentPatientLinkSerializer(StrictSerializer):
    patient_id = serializers.UUIDField()
    note = serializers.CharField(required=False, allow_blank=True, max_length=250)


class AppointmentPatientSummarySerializer(serializers.Serializer):
    national_id = serializers.CharField(read_only=True)
    alternate_identifier = serializers.CharField(read_only=True)
    file_number = serializers.CharField(read_only=True)
    full_name = serializers.CharField(read_only=True)
    mobile = serializers.CharField(read_only=True)
    landline = serializers.CharField(read_only=True)


class AppointmentReadSerializer(serializers.ModelSerializer):
    patient = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()
    followup_by_name = serializers.SerializerMethodField()
    doctor = serializers.SerializerMethodField()
    rescheduled_to_id = serializers.UUIDField(read_only=True, allow_null=True)
    created_by_id = serializers.IntegerField(read_only=True)
    updated_by_id = serializers.IntegerField(read_only=True)

    def to_representation(self, instance: Appointment) -> dict[str, Any]:
        data = super().to_representation(instance)
        if not self.context.get("can_read_patient_identifiers"):
            temporary = data["temporary_patient_info"]
            data["temporary_patient_info"] = {
                key: value
                for key, value in temporary.items()
                if key not in {"national_id", "alternate_identifier"}
            }
        return data

    class Meta:
        model = Appointment
        fields = [
            "id",
            "appointment_number",
            "patient_id",
            "patient",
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
            "created_by_name",
            "followup_by_name",
            "updated_by_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    @extend_schema_field(AppointmentPatientSummarySerializer(allow_null=True))
    def get_patient(self, obj: Appointment) -> dict[str, str] | None:
        return self.context.get("patient_summaries", {}).get(str(obj.patient_id))

    def get_created_by_name(self, obj: Appointment) -> str | None:
        return self.context.get("actor_names", {}).get(obj.created_by_id)

    def get_followup_by_name(self, obj: Appointment) -> str | None:
        actor_id = self.context.get("followup_actors", {}).get(obj.pk)
        return self.context.get("actor_names", {}).get(actor_id)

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


def appointment_read_context(appointments: list[Appointment], *, viewer: Any) -> dict[str, Any]:
    latest_followup = (
        AppointmentHistory.objects.filter(
            appointment_id=OuterRef("pk"), change_type=AppointmentHistory.ChangeType.FOLLOWUP
        )
        .exclude(old_value="", new_value=Appointment.FollowupStatus.NOT_CONTACTED)
        .exclude(old_value=F("new_value"))
        .order_by("-changed_at", "-pk")
    )
    followup_actors = dict(
        Appointment.objects.filter(pk__in=[item.pk for item in appointments])
        .annotate(followup_actor=Subquery(latest_followup.values("changed_by_id")[:1]))
        .values_list("pk", "followup_actor")
    )
    actor_ids = {item.created_by_id for item in appointments}
    actor_ids.update(actor for actor in followup_actors.values() if actor is not None)
    actors = get_user_model().objects.in_bulk(actor_ids)
    patients = (
        get_appointment_patient_summaries(
            {item.patient_id for item in appointments if item.patient_id is not None}
        )
        if appointments and viewer.has_perm("patients.read")
        else {}
    )
    return {
        "doctor_summaries": get_doctor_summaries({item.doctor_id for item in appointments}),
        "patient_summaries": patients,
        "actor_names": {
            actor_id: actor.get_full_name().strip() or actor.get_username()
            for actor_id, actor in actors.items()
        },
        "can_read_patient_identifiers": viewer.has_perm("patients.read"),
        "followup_actors": followup_actors,
    }
