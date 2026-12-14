"""Strict serializers for immutable insurer-owned tariff catalogues."""

from typing import Any

from rest_framework import serializers

from dr_saadat.apps.core.api.serializers import StrictSerializer
from dr_saadat.apps.insurance.models import InsuranceTariffItem, InsuranceTariffVersion


class InsuranceTariffItemInputSerializer(StrictSerializer):
    code = serializers.CharField(max_length=64, trim_whitespace=True)
    description = serializers.CharField(max_length=500, trim_whitespace=True)
    price_rial = serializers.IntegerField(min_value=0, max_value=999_999_999_999)

    def validate_code(self, value: str) -> str:
        if not value:
            raise serializers.ValidationError("Service code cannot be blank.")
        return value

    def validate_description(self, value: str) -> str:
        if not value:
            raise serializers.ValidationError("Service description cannot be blank.")
        return value


class InsuranceTariffVersionCreateSerializer(StrictSerializer):
    notes = serializers.CharField(required=False, allow_blank=True, max_length=4000)
    items = InsuranceTariffItemInputSerializer(many=True, allow_empty=False)

    def validate_items(self, value: list[dict[str, Any]]) -> list[dict[str, Any]]:
        codes = [item["code"].casefold() for item in value]
        if len(codes) != len(set(codes)):
            raise serializers.ValidationError("Service codes must be unique within a version.")
        return value


class InsuranceTariffItemReadSerializer(serializers.ModelSerializer):
    class Meta:
        model = InsuranceTariffItem
        fields = ("id", "code", "description", "price_rial", "created_at")


class InsuranceTariffVersionReadSerializer(serializers.ModelSerializer):
    insurer_id = serializers.UUIDField(read_only=True)
    items = InsuranceTariffItemReadSerializer(many=True, read_only=True)
    created_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = InsuranceTariffVersion
        fields: tuple[str, ...] = (
            "id",
            "insurer_id",
            "version_number",
            "is_active",
            "notes",
            "items",
            "created_by_id",
            "created_at",
        )


class InsuranceTariffVersionCreatedSerializer(InsuranceTariffVersionReadSerializer):
    tracking_code = serializers.CharField(read_only=True)

    class Meta(InsuranceTariffVersionReadSerializer.Meta):
        fields = (*InsuranceTariffVersionReadSerializer.Meta.fields, "tracking_code")


class InsuranceTariffVersionStatusInputSerializer(StrictSerializer):
    is_active = serializers.BooleanField()
    expected_affected_count = serializers.IntegerField(min_value=0)


class InsuranceTariffVersionOperationSerializer(serializers.Serializer):
    version = InsuranceTariffVersionReadSerializer(read_only=True)
    affected_count = serializers.IntegerField(read_only=True)
    tracking_code = serializers.CharField(read_only=True, allow_null=True)
