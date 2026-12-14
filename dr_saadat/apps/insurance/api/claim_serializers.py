"""Strict serializers for insurance claim and insurer receipt workflows."""

from datetime import date

from django.utils import timezone
from rest_framework import serializers

from dr_saadat.apps.core.api.serializers import StrictSerializer
from dr_saadat.apps.insurance.models import (
    InsuranceClaimBatch,
    InsuranceClaimLine,
    InsuranceClaimReview,
    InsuranceReceipt,
    InsuranceReceiptAllocation,
)


class InsuranceClaimReviewReadSerializer(serializers.ModelSerializer):
    reviewed_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = InsuranceClaimReview
        fields = (
            "id",
            "approved_amount_rial",
            "rejected_amount_rial",
            "rejection_reason",
            "reviewed_by_id",
            "reviewed_at",
            "note",
        )


class InsuranceClaimLineReadSerializer(serializers.ModelSerializer):
    referral_id = serializers.UUIDField(read_only=True)
    referral_number = serializers.CharField(source="referral.referral_number", read_only=True)
    patient_name = serializers.SerializerMethodField()
    file_number = serializers.SerializerMethodField()
    referral_issued_on = serializers.DateField(source="referral.issued_on", read_only=True)
    franchise_percent = serializers.DecimalField(
        source="referral.franchise_percent", max_digits=5, decimal_places=2, read_only=True
    )

    def get_patient_name(self, obj: InsuranceClaimLine) -> str:
        return (
            self.context.get("claim_patient_labels", {})
            .get(obj.patient_id, {})
            .get("full_name", "")
        )

    def get_file_number(self, obj: InsuranceClaimLine) -> str:
        return (
            self.context.get("claim_patient_labels", {})
            .get(obj.patient_id, {})
            .get("file_number", "")
        )

    reviews = InsuranceClaimReviewReadSerializer(many=True, read_only=True)

    class Meta:
        model = InsuranceClaimLine
        fields = (
            "id",
            "referral_id",
            "referral_number",
            "treatment_item_id",
            "patient_id",
            "patient_name",
            "file_number",
            "referral_issued_on",
            "franchise_percent",
            "treatment_date",
            "service_snapshot",
            "claimed_amount_rial",
            "approved_amount_rial",
            "rejected_amount_rial",
            "received_amount_rial",
            "status",
            "reviews",
            "created_at",
        )


class InsuranceClaimBatchReadSerializer(serializers.ModelSerializer):
    insurer_id = serializers.UUIDField(read_only=True)
    insurer_name = serializers.CharField(source="insurer.name", read_only=True)
    submitted_by_id = serializers.IntegerField(read_only=True)
    created_by_id = serializers.IntegerField(read_only=True)
    submitted_by_name = serializers.CharField(source="submitted_by.get_full_name", read_only=True)
    lines = InsuranceClaimLineReadSerializer(many=True, read_only=True)
    claimed_total_rial = serializers.SerializerMethodField()
    approved_total_rial = serializers.SerializerMethodField()
    received_total_rial = serializers.SerializerMethodField()

    class Meta:
        model = InsuranceClaimBatch
        fields: tuple[str, ...] = (
            "id",
            "batch_number",
            "insurer_id",
            "insurer_name",
            "status",
            "submitted_at",
            "sent_on",
            "documents_delivered_on",
            "submitted_by_id",
            "submitted_by_name",
            "created_by_id",
            "note",
            "claimed_total_rial",
            "approved_total_rial",
            "received_total_rial",
            "lines",
            "created_at",
        )

    def get_claimed_total_rial(self, obj: InsuranceClaimBatch) -> int:
        return sum(line.claimed_amount_rial for line in obj.lines.all())

    def get_approved_total_rial(self, obj: InsuranceClaimBatch) -> int:
        return sum(line.approved_amount_rial for line in obj.lines.all())

    def get_received_total_rial(self, obj: InsuranceClaimBatch) -> int:
        return sum(line.received_amount_rial for line in obj.lines.all())


class InsuranceClaimPrintPatientSerializer(StrictSerializer):
    id = serializers.UUIDField()
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    file_number = serializers.CharField()
    national_id = serializers.CharField(allow_blank=True)
    mobile = serializers.CharField(allow_blank=True)
    landline = serializers.CharField(allow_blank=True)


class InsuranceClaimBatchWriteResultSerializer(InsuranceClaimBatchReadSerializer):
    tracking_code = serializers.CharField(allow_null=True, read_only=True)

    class Meta(InsuranceClaimBatchReadSerializer.Meta):
        fields = (*InsuranceClaimBatchReadSerializer.Meta.fields, "tracking_code")


def _validate_actual_date(value: date | None) -> None:
    if value is not None and value > timezone.localdate():
        raise serializers.ValidationError("An actual insurance batch date cannot be in the future.")


class InsuranceClaimBatchDatesSerializer(StrictSerializer):
    sent_on = serializers.DateField(required=False, allow_null=False)
    documents_delivered_on = serializers.DateField(required=False, allow_null=True)

    def validate(self, attrs: dict[str, date | None]) -> dict[str, date | None]:
        errors = {}
        for field, value in attrs.items():
            try:
                _validate_actual_date(value)
            except serializers.ValidationError as exc:
                errors[field] = exc.detail
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class InsuranceClaimBatchCreateSerializer(StrictSerializer):
    unclaimed_only = serializers.BooleanField(required=False, default=False)
    sent_on = serializers.DateField(required=False, allow_null=False)
    insurer_id = serializers.UUIDField()
    referral_ids = serializers.ListField(
        child=serializers.UUIDField(), min_length=1, max_length=100
    )
    note = serializers.CharField(required=False, allow_blank=True, max_length=2000)

    def validate_sent_on(self, value: date) -> date:
        _validate_actual_date(value)
        return value

    def validate_referral_ids(self, value: list[object]) -> list[object]:
        if len(value) != len(set(value)):
            raise serializers.ValidationError("Referral IDs must be unique.")
        return value


class InsuranceClaimReviewDecisionSerializer(StrictSerializer):
    claim_line_id = serializers.UUIDField()
    approved_amount_rial = serializers.IntegerField(min_value=0)
    rejected_amount_rial = serializers.IntegerField(min_value=0)
    rejection_reason = serializers.CharField(required=False, allow_blank=True, max_length=500)
    note = serializers.CharField(required=False, allow_blank=True, max_length=500)


class InsuranceClaimBatchReviewSerializer(StrictSerializer):
    decisions = InsuranceClaimReviewDecisionSerializer(many=True, allow_empty=False)


class InsuranceReceiptAllocationInputSerializer(StrictSerializer):
    claim_line_id = serializers.UUIDField()
    amount_rial = serializers.IntegerField(min_value=1)


class InsuranceReceiptCreateSerializer(StrictSerializer):
    insurer_id = serializers.UUIDField()
    receipt_number = serializers.CharField(max_length=64)
    received_date = serializers.DateField()
    amount_rial = serializers.IntegerField(min_value=1)
    reference = serializers.CharField(required=False, allow_blank=True, max_length=128)
    note = serializers.CharField(required=False, allow_blank=True, max_length=500)
    allocations = InsuranceReceiptAllocationInputSerializer(many=True, allow_empty=False)

    def validate_receipt_number(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Receipt number cannot be blank.")
        return value

    def validate_allocations(self, value: list[dict[str, object]]) -> list[dict[str, object]]:
        identifiers = [entry["claim_line_id"] for entry in value]
        if len(identifiers) != len(set(identifiers)):
            raise serializers.ValidationError("A claim line may appear only once per receipt.")
        return value


class InsuranceReceiptAllocationReadSerializer(serializers.ModelSerializer):
    claim_line_id = serializers.UUIDField(read_only=True)
    allocated_by_id = serializers.IntegerField(read_only=True)
    claim_batch_number = serializers.CharField(
        source="claim_line.batch.batch_number", read_only=True
    )
    treatment_item_id = serializers.UUIDField(source="claim_line.treatment_item_id", read_only=True)

    class Meta:
        model = InsuranceReceiptAllocation
        fields = (
            "id",
            "claim_line_id",
            "claim_batch_number",
            "treatment_item_id",
            "amount_rial",
            "allocated_by_id",
            "created_at",
        )


class InsuranceReceiptReadSerializer(serializers.ModelSerializer):
    insurer_id = serializers.UUIDField(read_only=True)
    insurer_name = serializers.CharField(source="insurer.name", read_only=True)
    recorded_by_id = serializers.IntegerField(read_only=True)
    allocations = InsuranceReceiptAllocationReadSerializer(many=True, read_only=True)
    allocated_amount_rial = serializers.SerializerMethodField()
    unallocated_amount_rial = serializers.SerializerMethodField()

    class Meta:
        model = InsuranceReceipt
        fields = (
            "id",
            "insurer_id",
            "insurer_name",
            "receipt_number",
            "received_date",
            "amount_rial",
            "reference",
            "note",
            "recorded_by_id",
            "allocated_amount_rial",
            "unallocated_amount_rial",
            "allocations",
            "created_at",
        )

    def get_allocated_amount_rial(self, obj: InsuranceReceipt) -> int:
        return sum(item.amount_rial for item in obj.allocations.all())

    def get_unallocated_amount_rial(self, obj: InsuranceReceipt) -> int:
        return obj.amount_rial - self.get_allocated_amount_rial(obj)
