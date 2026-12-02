"""Strict API serializers for insurer claim batches and reviews."""

from decimal import Decimal
from typing import Any
from uuid import UUID

from rest_framework import serializers

from dr_saadat.apps.core.api.serializers import StrictSerializer
from dr_saadat.apps.insurance.models import (
    InsuranceClaim,
    InsuranceClaimBatch,
    InsuranceClaimReview,
)


class InsuranceClaimBatchCreateSerializer(StrictSerializer):
    insurer_id = serializers.UUIDField()
    submitted_on = serializers.DateField()
    treatment_item_ids = serializers.ListField(
        child=serializers.UUIDField(), allow_empty=False, min_length=1, max_length=500
    )
    idempotency_key = serializers.UUIDField()
    notes = serializers.CharField(required=False, allow_blank=True, max_length=4000)

    def validate_treatment_item_ids(self, value: list[UUID]) -> list[UUID]:
        if len(value) != len(set(value)):
            raise serializers.ValidationError("Treatment item IDs must be unique.")
        return value


class InsuranceClaimReviewCreateSerializer(StrictSerializer):
    accepted_amount_rial = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0"),
        max_value=Decimal("999999999999.99"),
    )
    rejected_amount_rial = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=0, max_value=999_999_999_999.99
    )
    reason = serializers.CharField(max_length=4000, trim_whitespace=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["accepted_amount_rial"] + attrs["rejected_amount_rial"] <= 0:
            raise serializers.ValidationError(
                "Accepted and rejected amounts cannot both be zero."
            )
        if not attrs["reason"]:
            raise serializers.ValidationError({"reason": "A review reason is required."})
        return attrs


class InsuranceClaimReviewReadSerializer(serializers.ModelSerializer):
    reviewed_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = InsuranceClaimReview
        fields = (
            "id",
            "review_number",
            "accepted_amount_rial",
            "rejected_amount_rial",
            "reason",
            "reviewed_by_id",
            "reviewed_at",
        )


class InsuranceClaimReadSerializer(serializers.ModelSerializer):
    remaining_amount_rial = serializers.DecimalField(
        max_digits=14, decimal_places=2, read_only=True
    )
    reviews = InsuranceClaimReviewReadSerializer(many=True, read_only=True)

    class Meta:
        model = InsuranceClaim
        fields = (
            "id",
            "batch_id",
            "treatment_item_id",
            "treatment_session_id",
            "patient_id",
            "session_number",
            "session_date",
            "tooth_details_snapshot",
            "insurance_service_snapshot",
            "referral_id",
            "referral_number_snapshot",
            "treatment_code_snapshot",
            "treatment_name_snapshot",
            "treatment_price_snapshot",
            "insurance_only",
            "claimed_amount_rial",
            "accepted_amount_rial",
            "rejected_amount_rial",
            "remaining_amount_rial",
            "status",
            "created_at",
            "reviews",
        )


class InsuranceClaimBatchReadSerializer(serializers.ModelSerializer):
    insurer_name = serializers.CharField(source="insurer.name", read_only=True)
    created_by_id = serializers.IntegerField(read_only=True)
    claims = InsuranceClaimReadSerializer(many=True, read_only=True)

    class Meta:
        model = InsuranceClaimBatch
        fields = (
            "id",
            "insurer_id",
            "insurer_name",
            "batch_number",
            "submitted_on",
            "notes",
            "created_by_id",
            "created_at",
            "claims",
        )
