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
