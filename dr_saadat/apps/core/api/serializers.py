"""Strict serializer bases for rejecting undeclared input fields."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from rest_framework import serializers
from rest_framework.exceptions import ErrorDetail


def _reject_unknown_fields(serializer: serializers.Serializer, data: Any) -> None:
    if not isinstance(data, Mapping):
        return

    writable_fields = {
        name for name, field in serializer.fields.items() if not field.read_only
    }
    unknown_fields = sorted(str(key) for key in data if key not in writable_fields)
    if unknown_fields:
        raise serializers.ValidationError(
            {
                field: [ErrorDetail("Unknown field.", code="unknown")]
                for field in unknown_fields
            }
        )


class StrictSerializer(serializers.Serializer):
    """Serializer base that rejects unknown and read-only input fields."""

    def to_internal_value(self, data: Any) -> dict[str, Any]:
        _reject_unknown_fields(self, data)
        return super().to_internal_value(data)


class StrictModelSerializer(serializers.ModelSerializer):
    """ModelSerializer base with the same strict input-field contract."""

    def to_internal_value(self, data: Any) -> dict[str, Any]:
        _reject_unknown_fields(self, data)
        return super().to_internal_value(data)
