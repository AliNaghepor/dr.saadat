"""Patient API serializers with strict identity and privacy validation."""

from __future__ import annotations

import re
from datetime import date
from typing import Any
from uuid import UUID

from django.utils import timezone
from rest_framework import serializers

from dr_saadat.apps.core.api.serializers import StrictModelSerializer, StrictSerializer
from dr_saadat.apps.organizations.application.assign_patient_organization import (
    get_active_organizations,
)
from dr_saadat.apps.patients.domain.jalali import jalali_to_gregorian
from dr_saadat.apps.patients.domain.normalization import (
    is_valid_iranian_national_id,
    normalize_digits,
    normalize_phone,
)
from dr_saadat.apps.patients.models import (
    Patient,
    PatientAllergy,
    PatientCondition,
    PatientMedication,
    PatientOption,
)
from dr_saadat.apps.workforce.application.doctors import (
    get_doctor_summary,
    is_active_doctor,
)


class PatientReadSerializer(serializers.ModelSerializer):
    operation_id = serializers.UUIDField(read_only=True, required=False)
    tracking_code = serializers.CharField(read_only=True, required=False)
    primary_doctor = serializers.SerializerMethodField()
    primary_doctor_id = serializers.UUIDField(read_only=True)

    def get_primary_doctor(self, obj: Patient) -> dict[str, str] | None:
        summaries = self.context.get("doctor_summaries", {})
        if obj.primary_doctor_id is not None and str(obj.primary_doctor_id) in summaries:
            return summaries[str(obj.primary_doctor_id)]
        return get_doctor_summary(obj.primary_doctor_id)

    organization_id = serializers.IntegerField(read_only=True)
    organization_name = serializers.CharField(
        source="organization.name", read_only=True, allow_null=True
    )

    class Meta:
        model = Patient
        fields = [
            "id",
            "file_number",
            "operation_id",
            "tracking_code",
            "national_id",
            "alternate_identifier",
            "first_name",
            "last_name",
            "gender",
            "birth_date",
            "birth_date_jalali",
            "father_name",
            "address",
            "landline",
            "mobile",
            "occupation",
            "education",
            "marital_status",
            "referral_source",
            "physical_pre_treatment_photo_received",
            "physical_post_treatment_photo_received",
            "physical_cbct_received",
            "organization_id",
            "organization_name",
            "primary_doctor_id",
            "primary_doctor",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class PatientWriteSerializer(StrictModelSerializer):
    organization_id = serializers.PrimaryKeyRelatedField(
        source="organization",
        queryset=get_active_organizations(),
        required=False,
        allow_null=True,
    )
    _birth_date: date | None = None
    primary_doctor_id = serializers.UUIDField(required=False, allow_null=True)
    birth_date_jalali = serializers.CharField(required=False, allow_blank=True, max_length=10)

    class Meta:
        model = Patient
        fields = [
            "national_id",
            "alternate_identifier",
            "first_name",
            "last_name",
            "gender",
            "birth_date_jalali",
            "father_name",
            "address",
            "landline",
            "mobile",
            "occupation",
            "education",
            "marital_status",
            "referral_source",
            "physical_pre_treatment_photo_received",
            "physical_post_treatment_photo_received",
            "physical_cbct_received",
            "organization_id",
            "primary_doctor_id",
        ]

    def validate_primary_doctor_id(self, value: UUID | None) -> UUID | None:
        if value is not None and not is_active_doctor(value):
            raise serializers.ValidationError("پزشک معالج باید از میان پزشکان فعال انتخاب شود.")
        return value

    def validate_birth_date_jalali(self, value: str) -> str:
        normalized = normalize_digits(value.strip()).replace("-", "/")
        if not normalized:
            self._birth_date = None
            return ""
        if not re.fullmatch(r"\d{4}/\d{2}/\d{2}", normalized):
            raise serializers.ValidationError(
                "تاریخ تولد شمسی را به صورت سال/ماه/روز وارد کنید؛ مانند ۱۳۷۵/۰۱/۱۵."
            )
        year, month, day = (int(part) for part in normalized.split("/"))
        try:
            self._birth_date = jalali_to_gregorian(year, month, day)
        except ValueError as exc:
            raise serializers.ValidationError("تاریخ تولد شمسی معتبر نیست.") from exc
        if self._birth_date > timezone.localdate():
            raise serializers.ValidationError("تاریخ تولد نمی‌تواند در آینده باشد.")
        return normalized

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        national_id = normalize_digits(
            attrs.get("national_id", getattr(self.instance, "national_id", ""))
        ).strip()
        alternate_id = attrs.get(
            "alternate_identifier", getattr(self.instance, "alternate_identifier", "")
        ).strip()

        if national_id:
            if not is_valid_iranian_national_id(national_id):
                raise serializers.ValidationError(
                    {"national_id": "کد ملی باید ۱۰ رقمی و دارای رقم کنترل معتبر باشد."}
                )
            if alternate_id:
                raise serializers.ValidationError(
                    {"alternate_identifier": "فقط یکی از کد ملی و شناسه جایگزین را وارد کنید."}
                )
            duplicate = Patient.objects.filter(national_id=national_id)
            if self.instance is not None:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                raise serializers.ValidationError(
                    {"national_id": "این کد ملی قبلاً برای بیمار دیگری ثبت شده است."}
                )
        else:
            if not alternate_id:
                raise serializers.ValidationError(
                    {
                        "alternate_identifier": "در صورت نداشتن کد ملی ایرانی، شناسه رسمی جایگزین الزامی است."
                    }
                )
            duplicate = Patient.objects.filter(alternate_identifier=alternate_id)
            if self.instance is not None:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                raise serializers.ValidationError(
                    {"alternate_identifier": "این شناسه جایگزین قبلاً ثبت شده است."}
                )

        attrs["national_id"] = national_id
        attrs["alternate_identifier"] = alternate_id
        for field in ("first_name", "last_name"):
            if field in attrs:
                attrs[field] = attrs[field].strip()
                if not attrs[field]:
                    blank_field: dict[str, str] = {field: "این فیلد نمی‌تواند خالی باشد."}
                    raise serializers.ValidationError(blank_field)

        for field in ("mobile", "landline"):
            if field in attrs:
                attrs[field] = normalize_phone(attrs[field])
        if attrs.get("mobile") and not (
            re.fullmatch(r"09\d{9}", attrs["mobile"])
            or re.fullmatch(r"\+[1-9]\d{7,14}", attrs["mobile"])
        ):
            raise serializers.ValidationError(
                {
                    "mobile": (
                        "شماره همراه ایرانی باید ۱۱ رقم و با ۰۹ شروع شود "
                        "یا شماره بین‌المللی با پیش‌شماره کشور باشد."
                    )
                }
            )
        if attrs.get("landline") and not (
            re.fullmatch(r"0\d{9,10}", attrs["landline"])
            or re.fullmatch(r"\+[1-9]\d{7,14}", attrs["landline"])
        ):
            raise serializers.ValidationError(
                {"landline": ("تلفن ثابت را با کد شهر یا در قالب بین‌المللی معتبر وارد کنید.")}
            )

        if "birth_date_jalali" in attrs:
            attrs["birth_date"] = self._birth_date

        required_fields = {
            "first_name": "نام",
            "last_name": "نام خانوادگی",
            "birth_date_jalali": "تاریخ تولد",
            "mobile": "تلفن همراه",
            "landline": "تلفن ثابت",
            "address": "نشانی",
        }
        demographic_fields = set(required_fields) | {
            "gender",
            "father_name",
            "occupation",
            "education",
            "referral_source",
            "marital_status",
            "national_id",
            "alternate_identifier",
        }
        # Preserve unrelated assignment-only PATCH requests. A demographic
        # create/edit must leave the required demographic fields complete.
        submitted = set(self.initial_data) if hasattr(self, "initial_data") else set(attrs)
        errors: dict[str, str] = {}
        if self.instance is None or submitted.intersection(demographic_fields):
            for field, label in required_fields.items():
                value = attrs.get(field, getattr(self.instance, field, ""))
                if not str(value or "").strip():
                    errors[field] = f"وارد کردن {label} الزامی است."
            gender = attrs.get("gender", getattr(self.instance, "gender", ""))
            if gender not in (Patient.Gender.MALE, Patient.Gender.FEMALE):
                errors["gender"] = "جنسیت بیمار را انتخاب کنید."

        if "primary_doctor_id" in submitted and attrs.get("primary_doctor_id") is None:
            errors["primary_doctor_id"] = "پزشک معالج اصلی را انتخاب کنید."

        # Keep historical option values unchanged, even after deactivation.
        for category in PatientOption.Category.values:
            if category not in submitted:
                continue
            value = attrs.get(category, "")
            previous = getattr(self.instance, category, None)
            if value and (self.instance is None or value != previous):
                if not PatientOption.objects.filter(
                    category=category, value=value, is_active=True
                ).exists():
                    errors[category] = (
                        "این گزینه در فهرست فعال مطب وجود ندارد؛ گزینه معتبر انتخاب کنید."
                    )
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class PatientAssignmentDoctorSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    full_name = serializers.SerializerMethodField()

    def get_full_name(self, doctor: Any) -> str:
        return f"{doctor.first_name} {doctor.last_name}".strip()


class AllergyInputSerializer(StrictSerializer):
    substance = serializers.CharField(max_length=150)
    reaction = serializers.CharField(max_length=250, required=False, allow_blank=True)
    severity = serializers.ChoiceField(choices=PatientAllergy.Severity.choices, default="unknown")
    notes = serializers.CharField(required=False, allow_blank=True)


class ConditionInputSerializer(StrictSerializer):
    name = serializers.CharField(max_length=150)
    description = serializers.CharField(required=False, allow_blank=True)
    diagnosed_on = serializers.DateField(required=False, allow_null=True)


class MedicationInputSerializer(StrictSerializer):
    name = serializers.CharField(max_length=150)
    dose = serializers.CharField(max_length=100, required=False, allow_blank=True)
    frequency = serializers.CharField(max_length=100, required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True)


class PatientMedicalUpdateSerializer(StrictSerializer):
    confirmed_absent = serializers.ListField(
        child=serializers.ChoiceField(choices=("allergies", "conditions", "medications")),
        max_length=3,
        required=False,
    )
    has_opg = serializers.BooleanField(required=False)
    physical_pre_treatment_photo_received = serializers.BooleanField(required=False)
    physical_post_treatment_photo_received = serializers.BooleanField(required=False)
    physical_cbct_received = serializers.BooleanField(required=False)
    allergies = AllergyInputSerializer(many=True, required=False)
    conditions = ConditionInputSerializer(many=True, required=False)
    medications = MedicationInputSerializer(many=True, required=False)


class PatientInitialMedicalSerializer(StrictSerializer):
    allergies: serializers.ListSerializer = serializers.ListSerializer(
        child=AllergyInputSerializer(), required=False, max_length=100
    )
    conditions: serializers.ListSerializer = serializers.ListSerializer(
        child=ConditionInputSerializer(), required=False, max_length=100
    )
    medications: serializers.ListSerializer = serializers.ListSerializer(
        child=MedicationInputSerializer(), required=False, max_length=100
    )


class PatientCreateSerializer(PatientWriteSerializer):
    primary_doctor_id = serializers.UUIDField(required=True)
    initial_medical = PatientInitialMedicalSerializer(required=False, write_only=True)

    class Meta(PatientWriteSerializer.Meta):
        fields = [*PatientWriteSerializer.Meta.fields, "initial_medical"]


class PatientUpdateSerializer(PatientWriteSerializer):
    medical_update = PatientInitialMedicalSerializer(required=False, write_only=True)

    def validate_medical_update(self, value: dict[str, Any]) -> dict[str, Any]:
        # A partial patient PATCH must not make nested clinical row fields optional.
        validated = PatientInitialMedicalSerializer(data=self.initial_data["medical_update"])
        validated.is_valid(raise_exception=True)
        return dict(validated.validated_data)

    class Meta(PatientWriteSerializer.Meta):
        fields = [*PatientWriteSerializer.Meta.fields, "medical_update"]


class PatientAllergyReadSerializer(serializers.ModelSerializer):
    class Meta:
        model = PatientAllergy
        fields = ["id", "substance", "reaction", "severity", "notes", "created_at"]
        read_only_fields = fields


class PatientConditionReadSerializer(serializers.ModelSerializer):
    class Meta:
        model = PatientCondition
        fields = ["id", "name", "description", "diagnosed_on", "created_at"]
        read_only_fields = fields


class PatientMedicationReadSerializer(serializers.ModelSerializer):
    class Meta:
        model = PatientMedication
        fields = ["id", "name", "dose", "frequency", "notes", "created_at"]
        read_only_fields = fields


class PatientOptionSerializer(StrictModelSerializer):
    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        category = attrs.get("category", getattr(self.instance, "category", ""))
        value = attrs.get("value", getattr(self.instance, "value", ""))
        if self.instance is not None and (
            category != self.instance.category or value != self.instance.value
        ):
            raise serializers.ValidationError(
                {"value": "شناسه و دسته گزینه پس از ثبت قابل تغییر نیست؛ عنوان را ویرایش کنید."}
            )
        if category == PatientOption.Category.MARITAL_STATUS and len(value) > 32:
            raise serializers.ValidationError({"value": "شناسه وضعیت تأهل حداکثر ۳۲ نویسه است."})
        label = attrs.get("label", getattr(self.instance, "label", ""))
        labels = PatientOption.objects.filter(category=category, label=label)
        if self.instance is not None:
            labels = labels.exclude(pk=self.instance.pk)
        if "label" in attrs and labels.exists():
            raise serializers.ValidationError({"label": "عنوان تکراری در این فهرست مجاز نیست."})
        duplicates = PatientOption.objects.filter(category=category, value=value)
        if self.instance is not None:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise serializers.ValidationError(
                {"value": "این گزینه قبلاً در همین فهرست ثبت شده است."}
            )
        return attrs

    class Meta:
        model = PatientOption
        fields = ["id", "category", "value", "label", "is_active", "sort_order"]
        read_only_fields = ["id"]
