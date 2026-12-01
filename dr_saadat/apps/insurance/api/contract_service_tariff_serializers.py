"""Serializers for immutable contract-specific insurance service tariffs."""

from decimal import Decimal
from typing import Any

from rest_framework import serializers

from dr_saadat.apps.core.api.serializers import StrictSerializer
from dr_saadat.apps.insurance.models import InsuranceContractServiceTariffVersion


class ContractServiceTariffCreateSerializer(StrictSerializer):
    insurance_service_id = serializers.UUIDField()
    price_rial = serializers.IntegerField(min_value=0)
    valid_from = serializers.DateField()
    valid_to = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=4000)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        valid_to = attrs.get("valid_to")
        if valid_to is not None and valid_to < attrs["valid_from"]:
            raise serializers.ValidationError(
                {"valid_to": "Tariff end date cannot precede its start date."}
            )
        return attrs


class ContractServiceTariffReadSerializer(serializers.ModelSerializer):
    insurance_service_code = serializers.CharField(
        source="insurance_service.code", read_only=True
    )
    insurance_service_title = serializers.CharField(
        source="insurance_service.title", read_only=True
    )
    insurer_id = serializers.UUIDField(source="insurance_service.insurer_id", read_only=True)
    contract_number = serializers.CharField(source="contract.contract_number", read_only=True)
    created_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = InsuranceContractServiceTariffVersion
        fields = (
            "id",
            "contract_id",
            "contract_number",
            "insurer_id",
            "insurance_service_id",
            "insurance_service_code",
            "insurance_service_title",
            "version_number",
            "price_rial",
            "valid_from",
            "valid_to",
            "notes",
            "created_by_id",
            "created_at",
        )
