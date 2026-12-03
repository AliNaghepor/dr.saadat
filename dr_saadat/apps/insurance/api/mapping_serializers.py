"""Strict serializers for clinic tariff to insurer service mappings."""

from typing import Any

from rest_framework import serializers

from dr_saadat.apps.core.api.serializers import StrictSerializer
from dr_saadat.apps.insurance.models import TariffInsuranceServiceMapping


class TariffInsuranceMappingCreateSerializer(StrictSerializer):
    tariff_id = serializers.UUIDField()
    insurance_service_id = serializers.UUIDField()


class TariffInsuranceMappingUpdateSerializer(StrictSerializer):
    is_active = serializers.BooleanField()

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if not attrs:
            raise serializers.ValidationError("At least one field is required.")
        return attrs


class TariffInsuranceMappingReadSerializer(serializers.ModelSerializer):
    tariff_id = serializers.UUIDField(read_only=True)
    insurance_service_id = serializers.UUIDField(read_only=True)
    tariff_code = serializers.CharField(source="tariff.code", read_only=True)
    tariff_name = serializers.CharField(source="tariff.name", read_only=True)
    insurer_id = serializers.UUIDField(source="insurance_service.insurer_id", read_only=True)
    insurer_code = serializers.CharField(source="insurance_service.insurer.code", read_only=True)
    insurer_name = serializers.CharField(source="insurance_service.insurer.name", read_only=True)
    insurance_service_code = serializers.CharField(source="insurance_service.code", read_only=True)
    insurance_service_title = serializers.CharField(
        source="insurance_service.title", read_only=True
    )
    created_by_id = serializers.IntegerField(read_only=True)
    updated_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = TariffInsuranceServiceMapping
        fields = (
            "id",
            "tariff_id",
            "tariff_code",
            "tariff_name",
            "insurer_id",
            "insurer_code",
            "insurer_name",
            "insurance_service_id",
            "insurance_service_code",
            "insurance_service_title",
            "is_active",
            "created_by_id",
            "updated_by_id",
            "created_at",
            "updated_at",
        )
