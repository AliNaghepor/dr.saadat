"""Request and response contracts for identity endpoints."""

from collections.abc import Mapping
from typing import Any

from rest_framework import serializers


class LoginRequestSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150, trim_whitespace=False)
    password = serializers.CharField(
        max_length=128,
        trim_whitespace=False,
        write_only=True,
        style={"input_type": "password"},
    )

    def to_internal_value(self, data: Any) -> dict[str, Any]:
        if not isinstance(data, Mapping):
            return super().to_internal_value(data)
        unknown_fields = set(data) - set(self.fields)
        if unknown_fields:
            raise serializers.ValidationError(
                {field: ["Unknown field."] for field in sorted(unknown_fields)}
            )
        return super().to_internal_value(data)


class PasswordChangeRequestSerializer(serializers.Serializer):
    current_password = serializers.CharField(
        max_length=128,
        trim_whitespace=False,
        write_only=True,
        style={"input_type": "password"},
    )
    new_password = serializers.CharField(
        max_length=128,
        min_length=8,
        trim_whitespace=False,
        write_only=True,
        style={"input_type": "password"},
    )

    def to_internal_value(self, data: Any) -> dict[str, Any]:
        if not isinstance(data, Mapping):
            return super().to_internal_value(data)
        unknown_fields = set(data) - set(self.fields)
        if unknown_fields:
            raise serializers.ValidationError(
                {field: ["Unknown field."] for field in sorted(unknown_fields)}
            )
        return super().to_internal_value(data)


class CSRFTokenResponseSerializer(serializers.Serializer):
    csrf_token = serializers.CharField()


class AuthenticatedUserSerializer(serializers.Serializer):
    username = serializers.CharField()
    is_superuser = serializers.BooleanField()
    account_status = serializers.ChoiceField(choices=("active", "inactive", "locked"))
    must_change_password = serializers.BooleanField()
    roles = serializers.ListField(child=serializers.CharField())
    permissions = serializers.ListField(child=serializers.CharField())


class LoginResponseSerializer(serializers.Serializer):
    user = AuthenticatedUserSerializer()
    csrf_token = serializers.CharField()


class PermissionsResponseSerializer(serializers.Serializer):
    permissions = serializers.ListField(child=serializers.CharField())
