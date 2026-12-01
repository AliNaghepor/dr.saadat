"""Strict serializers for insurer-owned insurance services."""

from typing import Any

from rest_framework import serializers

from dr_saadat.apps.core.api.serializers import StrictSerializer
from dr_saadat.apps.insurance.models import InsuranceService


class InsuranceServiceCreateSerializer(StrictSerializer):
    insurer_id = serializers.UUIDField()
    code = serializers.RegexField(
        regex=r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,63}$",
        max_length=64,
    )
    title = serializers.CharField(max_length=250)
    description = serializers.CharField(required=False, allow_blank=True, max_length=4000)
    is_active = serializers.BooleanField(required=False)

    def validate_code(self, value: str) -> str:
        return value.strip().upper()

    def validate_title(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Service title cannot be blank.")
        return value


class InsuranceServiceUpdateSerializer(StrictSerializer):
    title = serializers.CharField(required=False, max_length=250)
    description = serializers.CharField(required=False, allow_blank=True, max_length=4000)
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if not attrs:
            raise serializers.ValidationError("At least one field is required.")
        return attrs

    def validate_title(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Service title cannot be blank.")
        return value


class InsuranceServiceReadSerializer(serializers.ModelSerializer):
    insurer_code = serializers.CharField(source="insurer.code", read_only=True)
    insurer_name = serializers.CharField(source="insurer.name", read_only=True)
    created_by_id = serializers.IntegerField(read_only=True)
    updated_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = InsuranceService
        fields = (
            "id",
            "insurer_id",
            "insurer_code",
            "insurer_name",
            "code",
            "title",
            "description",
            "is_active",
            "created_by_id",
            "updated_by_id",
            "created_at",
            "updated_at",
        )
