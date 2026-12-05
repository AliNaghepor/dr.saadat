"""Strict API serializers for workday close and reopen commands."""

from typing import Any

from rest_framework import serializers


class WorkdayCloseSerializer(serializers.Serializer):
    business_date = serializers.DateField(required=False)

    def to_internal_value(self, data: Any) -> dict[str, Any]:
        if not isinstance(data, dict) or set(data) - {"business_date"}:
            raise serializers.ValidationError("Only business_date is accepted.")
        return super().to_internal_value(data)


class WorkdayReopenSerializer(serializers.Serializer):
    business_date = serializers.DateField()
    reason = serializers.CharField(min_length=3, max_length=500, trim_whitespace=True)

    def to_internal_value(self, data: Any) -> dict[str, Any]:
        if not isinstance(data, dict) or set(data) - {"business_date", "reason"}:
            raise serializers.ValidationError("Only business_date and reason are accepted.")
        return super().to_internal_value(data)


class WorkdaySnapshotResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    version = serializers.IntegerField()
    totals = serializers.JSONField()
    sha256 = serializers.CharField()
    captured_at = serializers.DateTimeField()


class WorkdayCurrentResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    business_date = serializers.DateField()
    state = serializers.CharField()
    opened_at = serializers.DateTimeField(allow_null=True)
    closed_at = serializers.DateTimeField(allow_null=True)
    closed_by_label_snapshot = serializers.CharField(allow_null=True)
    reopen_reason = serializers.CharField(allow_null=True)
    latest_snapshot = WorkdaySnapshotResponseSerializer(allow_null=True)


class WorkdayDetailResponseSerializer(WorkdayCurrentResponseSerializer):
    reopened_by = serializers.IntegerField(allow_null=True)


class WorkdayCloseResponseSerializer(serializers.Serializer):
    business_date = serializers.DateField()
    state = serializers.CharField()
    snapshot = WorkdaySnapshotResponseSerializer(allow_null=True)
