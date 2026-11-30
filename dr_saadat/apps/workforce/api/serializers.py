"""Doctor API serialization and validation."""

from typing import Any

from rest_framework import serializers

from dr_saadat.apps.core.api.serializers import StrictModelSerializer

from dr_saadat.apps.workforce.models import Doctor


class DoctorSerializer(StrictModelSerializer):
    class Meta:
        model = Doctor
        fields = [
            "id",
            "first_name",
            "last_name",
            "license_number",
            "specialty",
            "phone",
            "email",
            "notes",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_license_number(self, value: str) -> str:
        value = value.strip()
        duplicates = Doctor.objects.filter(license_number=value) if value else Doctor.objects.none()
        if self.instance is not None:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise serializers.ValidationError("This professional license number is already in use.")
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        first_name = attrs.get("first_name", getattr(self.instance, "first_name", "")).strip()
        last_name = attrs.get("last_name", getattr(self.instance, "last_name", "")).strip()
        if not first_name or not last_name:
            raise serializers.ValidationError("Doctor first and last names are required.")
        if "first_name" in attrs:
            attrs["first_name"] = first_name
        if "last_name" in attrs:
            attrs["last_name"] = last_name
        return attrs
