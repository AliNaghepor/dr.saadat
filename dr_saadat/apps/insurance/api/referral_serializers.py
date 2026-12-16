"""Strict serializers for insurance referral workflows."""

from decimal import Decimal
from typing import Any

from rest_framework import serializers

from dr_saadat.apps.core.api.serializers import StrictSerializer
from dr_saadat.apps.insurance.models import InsuranceReferral, InsuranceReferralStatusHistory


class InsuranceReferralCreateSerializer(StrictSerializer):
    patient_id = serializers.UUIDField()
    insurer_id = serializers.UUIDField(required=False)
    contract_id = serializers.UUIDField(required=False)
    issued_on = serializers.DateField(required=False)
    expires_at = serializers.DateField(required=False)
    referral_number = serializers.CharField(max_length=64)
    policy_number = serializers.CharField(required=False, allow_blank=True, max_length=64)
    cap_amount_rial = serializers.IntegerField(min_value=0)
    franchise_percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal("0"), max_value=Decimal("100")
    )
    notes = serializers.CharField(required=False, allow_blank=True, max_length=4000)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs.get("insurer_id") is None and attrs.get("contract_id") is None:
            raise serializers.ValidationError("An insurer is required.")
        if attrs.get("insurer_id") is not None and attrs.get("expires_at") is None:
            raise serializers.ValidationError({"expires_at": "This field is required."})
        if (
            attrs.get("issued_on")
            and attrs.get("expires_at")
            and attrs["expires_at"] < attrs["issued_on"]
        ):
            raise serializers.ValidationError({"expires_at": "پایان اعتبار پیش از تاریخ صدور است."})
        return attrs

    def validate_referral_number(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Referral number cannot be blank.")
        return value


class ReferralTermsSerializer(StrictSerializer):
    updated_at = serializers.DateTimeField()
    franchise_percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal("0"), max_value=Decimal("100")
    )


class InsuranceReferralSendSerializer(StrictSerializer):
    note = serializers.CharField(required=False, allow_blank=True, max_length=250)


class InsuranceReferralStatusHistorySerializer(serializers.ModelSerializer):
    changed_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = InsuranceReferralStatusHistory
        fields = ("id", "action", "changed_by_id", "changed_at", "note")


class InsuranceReferralReadSerializer(serializers.ModelSerializer):
    insurer_id = serializers.UUIDField(read_only=True)
    insurer_name = serializers.CharField(source="insurer.name", read_only=True)
    expiry_date = serializers.DateField(source="expires_at", read_only=True)
    is_sent = serializers.SerializerMethodField()
    used_cap_rial = serializers.SerializerMethodField()
    remaining_cap_rial = serializers.SerializerMethodField()
    alerts = serializers.SerializerMethodField()

    class Meta:
        model = InsuranceReferral
        fields = (
            "id",
            "patient_id",
            "contract_id",
            "insurer_id",
            "updated_at",
            "issued_on",
            "expires_at",
            "insurer_name",
            "referral_number",
            "policy_number",
            "cap_amount_rial",
            "franchise_percent",
            "created_at",
            "expiry_date",
            "is_sent",
            "sent_at",
            "used_cap_rial",
            "remaining_cap_rial",
            "alerts",
            "notes",
        )

    def get_is_sent(self, obj: InsuranceReferral) -> bool:
        return obj.is_sent

    def get_used_cap_rial(self, obj: InsuranceReferral) -> int:
        return obj.cap_amount_rial - self.get_remaining_cap_rial(obj)

    def get_remaining_cap_rial(self, obj: InsuranceReferral) -> int:
        from dr_saadat.apps.insurance.application.referrals import referral_remaining_capacity

        return referral_remaining_capacity(obj)

    def get_alerts(self, obj: InsuranceReferral) -> list[str]:
        return obj.alerts()
