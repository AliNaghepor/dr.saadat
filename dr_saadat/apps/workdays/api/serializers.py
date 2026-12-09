"""Strict API serializers for workday close and reopen commands."""

from typing import Any

from rest_framework import serializers


class WorkdayCloseSerializer(serializers.Serializer):
    business_date = serializers.DateField(required=False)
    cash_counted_rial = serializers.IntegerField(
        required=False, min_value=0, max_value=9_223_372_036_854_775_807
    )
    cash_variance_reason = serializers.CharField(
        required=False, min_length=3, max_length=500, trim_whitespace=True
    )

    def to_internal_value(self, data: Any) -> dict[str, Any]:
        allowed = {"business_date", "cash_counted_rial", "cash_variance_reason"}
        if not isinstance(data, dict) or set(data) - allowed:
            raise serializers.ValidationError(
                "Only business_date, cash_counted_rial and cash_variance_reason are accepted."
            )
        return super().to_internal_value(data)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        reason = attrs.get("cash_variance_reason", "")
        if reason and "cash_counted_rial" not in attrs:
            raise serializers.ValidationError(
                {
                    "cash_variance_reason": "A physical cash count is required with a variance reason."
                }
            )
        return attrs


class WorkdayReopenSerializer(serializers.Serializer):
    business_date = serializers.DateField()
    reason = serializers.CharField(min_length=3, max_length=500, trim_whitespace=True)

    def to_internal_value(self, data: Any) -> dict[str, Any]:
        if not isinstance(data, dict) or set(data) - {"business_date", "reason"}:
            raise serializers.ValidationError("Only business_date and reason are accepted.")
        return super().to_internal_value(data)


class WorkdaySnapshotReadSerializer(serializers.Serializer):
    id = serializers.CharField()
    version = serializers.IntegerField()
    totals = serializers.JSONField()
    sha256 = serializers.CharField()
    captured_at = serializers.DateTimeField()


class WorkdayReadSerializer(serializers.Serializer):
    id = serializers.CharField()
    business_date = serializers.DateField()
    state = serializers.CharField()
    opened_at = serializers.DateTimeField(allow_null=True)
    closed_at = serializers.DateTimeField(allow_null=True)
    closed_by_label_snapshot = serializers.CharField(allow_null=True, allow_blank=True)
    reopened_by = serializers.CharField(required=False, allow_null=True)
    reopen_reason = serializers.CharField(allow_null=True, allow_blank=True)
    latest_snapshot = WorkdaySnapshotReadSerializer(allow_null=True)


class WorkdayCloseResponseSerializer(serializers.Serializer):
    business_date = serializers.DateField()
    state = serializers.CharField()
    snapshot = WorkdaySnapshotReadSerializer(allow_null=True)


class WorkdayReopenResponseSerializer(serializers.Serializer):
    business_date = serializers.DateField()
    state = serializers.CharField()
    reason = serializers.CharField()
