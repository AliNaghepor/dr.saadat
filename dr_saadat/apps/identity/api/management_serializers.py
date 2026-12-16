"""Validated contracts for user, role, and permission administration."""

from collections.abc import Mapping
from typing import Any

from django.contrib.auth import get_user_model
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.validators import RegexValidator
from rest_framework import serializers
from rest_framework.validators import UniqueValidator

from dr_saadat.apps.identity.models import PermissionCode, Role

User = get_user_model()


class StrictSerializer(serializers.Serializer):
    """Reject undeclared input instead of silently ignoring privileged fields."""

    def to_internal_value(self, data: Any) -> dict[str, Any]:
        if isinstance(data, Mapping):
            unknown = set(data) - set(self.fields)
            if unknown:
                raise serializers.ValidationError(
                    {field: ["Unknown field."] for field in sorted(unknown)}
                )
        return super().to_internal_value(data)


class UserCreateSerializer(StrictSerializer):
    username = serializers.CharField(
        max_length=150,
        validators=[UnicodeUsernameValidator(), UniqueValidator(queryset=User.objects.all())],
    )
    first_name = serializers.CharField(max_length=150, allow_blank=True, required=False)
    last_name = serializers.CharField(max_length=150, allow_blank=True, required=False)
    password = serializers.CharField(
        max_length=128, min_length=8, write_only=True, trim_whitespace=False
    )


class UserUpdateSerializer(StrictSerializer):
    first_name = serializers.CharField(max_length=150, allow_blank=True, required=False)
    last_name = serializers.CharField(max_length=150, allow_blank=True, required=False)


class PasswordResetSerializer(StrictSerializer):
    password = serializers.CharField(
        max_length=128, min_length=8, write_only=True, trim_whitespace=False
    )


class RoleCreateSerializer(StrictSerializer):
    code = serializers.CharField(
        max_length=64,
        validators=[
            RegexValidator(regex=r"^[a-z][a-z0-9_]*$"),
            UniqueValidator(queryset=Role.objects.all()),
        ],
    )
    name = serializers.CharField(max_length=100)
    permission_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1), required=False, allow_empty=True
    )

    def validate_permission_ids(self, value: list[int]) -> list[int]:
        found = set(
            PermissionCode.objects.filter(pk__in=value, is_active=True).values_list("pk", flat=True)
        )
        if set(value) - found:
            raise serializers.ValidationError("Every assigned permission must exist and be active.")
        return sorted(set(value))


class RoleUpdateSerializer(StrictSerializer):
    name = serializers.CharField(max_length=100, required=False)
    is_active = serializers.BooleanField(required=False)
    permission_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1), required=False, allow_empty=True
    )

    def validate_permission_ids(self, value: list[int]) -> list[int]:
        found = set(
            PermissionCode.objects.filter(pk__in=value, is_active=True).values_list("pk", flat=True)
        )
        missing = sorted(set(value) - found)
        if missing:
            raise serializers.ValidationError("Every assigned permission must exist and be active.")
        return sorted(set(value))


class RoleAssignmentSerializer(StrictSerializer):
    role_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), allow_empty=True)

    def validate_role_ids(self, value: list[int]) -> list[int]:
        found = set(Role.objects.filter(pk__in=value, is_active=True).values_list("pk", flat=True))
        if set(value) - found:
            raise serializers.ValidationError("Every assigned role must exist and be active.")
        return sorted(set(value))


class UserAdminSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    username = serializers.CharField()
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    is_active = serializers.BooleanField()
    is_locked = serializers.BooleanField()
    must_change_password = serializers.BooleanField()
    account_status = serializers.ChoiceField(choices=("active", "inactive", "locked"))
    date_joined = serializers.DateTimeField()
    last_login = serializers.DateTimeField(allow_null=True)
    roles = serializers.ListField(child=serializers.CharField())


class UserAdminPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = UserAdminSerializer(many=True)


class RoleAdminSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    code = serializers.CharField()
    name = serializers.CharField()
    is_active = serializers.BooleanField()
    permissions = serializers.ListField(child=serializers.CharField())


class RoleAdminPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = RoleAdminSerializer(many=True)


class PermissionCatalogItemSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    code = serializers.CharField()
    description = serializers.CharField()
