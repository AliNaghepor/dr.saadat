"""Patient API serializers with strict identity and privacy validation."""

from __future__ import annotations

import re
from datetime import date
from typing import Any
from uuid import UUID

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
            "organization_id",
            "primary_doctor_id",
        ]

    def validate_primary_doctor_id(self, value: UUID | None) -> UUID | None:
        if value is not None and not is_active_doctor(value):
            raise serializers.ValidationError("Select an existing active doctor.")
        return value

    def validate_birth_date_jalali(self, value: str) -> str:
        normalized = normalize_digits(value.strip()).replace("-", "/")
        if not normalized:
            self._birth_date = None
            return ""
        if not re.fullmatch(r"\d{4}/\d{2}/\d{2}", normalized):
            raise serializers.ValidationError("Use Jalali date format YYYY/MM/DD.")
        year, month, day = (int(part) for part in normalized.split("/"))
        try:
            self._birth_date = jalali_to_gregorian(year, month, day)
        except ValueError as exc:
            raise serializers.ValidationError("Enter a valid Jalali date.") from exc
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
                    {"national_id": "Enter a valid 10-digit Iranian national ID."}
                )
            if alternate_id:
                raise serializers.ValidationError(
                    {"alternate_identifier": "Use either national_id or alternate_identifier."}
                )
            duplicate = Patient.objects.filter(national_id=national_id)
            if self.instance is not None:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                raise serializers.ValidationError(
                    {"national_id": "A patient with this national ID already exists."}
                )
        else:
            if not alternate_id:
                raise serializers.ValidationError(
                    {"alternate_identifier": "Required when the patient has no national ID."}
                )
            duplicate = Patient.objects.filter(alternate_identifier=alternate_id)
            if self.instance is not None:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                raise serializers.ValidationError(
                    {"alternate_identifier": "This alternate identifier is already in use."}
                )

        attrs["national_id"] = national_id
        attrs["alternate_identifier"] = alternate_id
        for field in ("first_name", "last_name"):
            if field in attrs:
                attrs[field] = attrs[field].strip()
                if not attrs[field]:
                    errors: dict[str, str] = {field: "This field may not be blank."}
                    raise serializers.ValidationError(errors)

        for field in ("mobile", "landline"):
            if field in attrs:
                attrs[field] = normalize_phone(attrs[field])
        if attrs.get("mobile") and not (
            re.fullmatch(r"09\\d{9}", attrs["mobile"])
            or re.fullmatch(r"\\+[1-9]\\d{7,14}", attrs["mobile"])
        ):
            raise serializers.ValidationError(
                {"mobile": "Enter an Iranian mobile number or an international E.164 number."}
            )
        if attrs.get("landline") and not (
            re.fullmatch(r"0\\d{9,10}", attrs["landline"])
            or re.fullmatch(r"\\+[1-9]\\d{7,14}", attrs["landline"])
        ):
            raise serializers.ValidationError(
                {"landline": "Enter a valid Iranian landline or international E.164 number."}
            )

        if "birth_date_jalali" in attrs:
            attrs["birth_date"] = self._birth_date
        return attrs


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
    has_opg = serializers.BooleanField(required=False)
    allergies = AllergyInputSerializer(many=True, required=False)
    conditions = ConditionInputSerializer(many=True, required=False)
    medications = MedicationInputSerializer(many=True, required=False)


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
        duplicates = PatientOption.objects.filter(category=category, value=value)
        if self.instance is not None:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise serializers.ValidationError(
                {"value": "This option already exists in the selected category."}
            )
        return attrs

    class Meta:
        model = PatientOption
        fields = ["id", "category", "value", "label", "is_active", "sort_order"]
        read_only_fields = ["id"]
