"""Strict API serializers for insurer and contract administration."""

from typing import Any

from rest_framework import serializers

from dr_saadat.apps.core.api.serializers import StrictSerializer
from dr_saadat.apps.insurance.models import InsuranceContract, Insurer


class InsurerWriteSerializer(StrictSerializer):
    code = serializers.RegexField(
        regex=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$",
        max_length=32,
    )
    name = serializers.CharField(max_length=200)
    contact_person = serializers.CharField(required=False, allow_blank=True, max_length=150)
    phone = serializers.CharField(required=False, allow_blank=True, max_length=32)
    email = serializers.EmailField(required=False, allow_blank=True)
    address = serializers.CharField(required=False, allow_blank=True, max_length=4000)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=4000)
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if self.instance is not None and not attrs:
            raise serializers.ValidationError("At least one field is required.")
        return attrs

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Insurer name cannot be blank.")
        return value


class InsurerReadSerializer(serializers.ModelSerializer):
    created_by_id = serializers.IntegerField(read_only=True)
    updated_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Insurer
        fields = (
            "id",
            "code",
            "name",
            "contact_person",
            "phone",
            "email",
            "address",
            "notes",
            "is_active",
            "created_by_id",
            "updated_by_id",
            "created_at",
            "updated_at",
        )


class InsuranceContractCreateSerializer(StrictSerializer):
    insurer_id = serializers.UUIDField()
    contract_number = serializers.CharField(max_length=64)
    name = serializers.CharField(max_length=200)
    valid_from = serializers.DateField()
    valid_to = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=4000)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        valid_to = attrs.get("valid_to")
        if valid_to is not None and valid_to < attrs["valid_from"]:
            raise serializers.ValidationError(
                {"valid_to": "Contract end date cannot precede its start date."}
            )
        if not attrs["contract_number"].strip():
            raise serializers.ValidationError(
                {"contract_number": "Contract number cannot be blank."}
            )
        if not attrs["name"].strip():
            raise serializers.ValidationError({"name": "Contract name cannot be blank."})
        return attrs


class InsuranceContractUpdateSerializer(StrictSerializer):
    name = serializers.CharField(required=False, max_length=200)
    valid_from = serializers.DateField(required=False)
    valid_to = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=4000)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if not attrs:
            raise serializers.ValidationError("At least one field is required.")
        instance = self.instance
        if not isinstance(instance, InsuranceContract):
            raise AssertionError("InsuranceContractUpdateSerializer requires a contract instance.")
        valid_from = attrs.get("valid_from", instance.valid_from)
        valid_to = attrs.get("valid_to", instance.valid_to)
        if valid_to is not None and valid_to < valid_from:
            raise serializers.ValidationError(
                {"valid_to": "Contract end date cannot precede its start date."}
            )
        if "name" in attrs and not attrs["name"].strip():
            raise serializers.ValidationError({"name": "Contract name cannot be blank."})
        return attrs


class InsuranceContractReadSerializer(serializers.ModelSerializer):
    insurer_code = serializers.CharField(source="insurer.code", read_only=True)
    insurer_name = serializers.CharField(source="insurer.name", read_only=True)
    created_by_id = serializers.IntegerField(read_only=True)
    updated_by_id = serializers.IntegerField(read_only=True)
    is_valid_today = serializers.SerializerMethodField()

    class Meta:
        model = InsuranceContract
        fields = (
            "id",
            "insurer_id",
            "insurer_code",
            "insurer_name",
            "contract_number",
            "name",
            "valid_from",
            "valid_to",
            "status",
            "notes",
            "is_valid_today",
            "created_by_id",
            "updated_by_id",
            "created_at",
            "updated_at",
        )

    def get_is_valid_today(self, obj: InsuranceContract) -> bool:
        return obj.is_valid_on()
