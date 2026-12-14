"""Strict API serializers for insurer and contract administration."""

from decimal import Decimal
from typing import Any

from rest_framework import serializers

from dr_saadat.apps.core.api.serializers import StrictSerializer
from dr_saadat.apps.insurance.models import (
    InsuranceContract,
    Insurer,
    Tariff,
    TariffCategory,
    TariffVersion,
)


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
    clinic_commitment_cap_rial = serializers.IntegerField(
        required=False, allow_null=True, min_value=1, max_value=999_999_999_999_999
    )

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
        fields: tuple[str, ...] = (
            "id",
            "code",
            "name",
            "contact_person",
            "phone",
            "email",
            "address",
            "notes",
            "is_active",
            "clinic_commitment_cap_rial",
            "created_by_id",
            "updated_by_id",
            "created_at",
            "updated_at",
        )


class InsurerWriteResultSerializer(InsurerReadSerializer):
    tracking_code = serializers.CharField(allow_null=True, read_only=True)

    class Meta(InsurerReadSerializer.Meta):
        fields = (*InsurerReadSerializer.Meta.fields, "tracking_code")


class InsuranceContractCreateSerializer(StrictSerializer):
    insurer_id = serializers.UUIDField()
    contract_number = serializers.CharField(max_length=64)
    name = serializers.CharField(max_length=200)
    valid_from = serializers.DateField()
    valid_to = serializers.DateField(required=False, allow_null=True)
    franchise_percent = serializers.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0"),
        max_value=Decimal("100"),
        required=False,
    )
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
    franchise_percent = serializers.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0"),
        max_value=Decimal("100"),
        required=False,
    )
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
            "franchise_percent",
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


class TariffCategoryCreateSerializer(StrictSerializer):
    code = serializers.RegexField(
        regex=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$",
        max_length=32,
    )
    name = serializers.CharField(max_length=150)
    description = serializers.CharField(required=False, allow_blank=True, max_length=4000)
    sort_order = serializers.IntegerField(required=False, min_value=0, max_value=32767)
    is_active = serializers.BooleanField(required=False)

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Category name cannot be blank.")
        return value


class TariffCategoryUpdateSerializer(StrictSerializer):
    name = serializers.CharField(required=False, max_length=150)
    description = serializers.CharField(required=False, allow_blank=True, max_length=4000)
    sort_order = serializers.IntegerField(required=False, min_value=0, max_value=32767)
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if not attrs:
            raise serializers.ValidationError("At least one field is required.")
        return attrs

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Category name cannot be blank.")
        return value


class TariffCategoryReadSerializer(serializers.ModelSerializer):
    created_by_id = serializers.IntegerField(read_only=True)
    updated_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = TariffCategory
        fields = (
            "id",
            "code",
            "name",
            "description",
            "sort_order",
            "is_active",
            "created_by_id",
            "updated_by_id",
            "created_at",
            "updated_at",
        )


class TariffCreateSerializer(StrictSerializer):
    code = serializers.RegexField(
        regex=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$",
        max_length=64,
    )
    name = serializers.CharField(max_length=250)
    category_id = serializers.UUIDField()
    description = serializers.CharField(required=False, allow_blank=True, max_length=4000)
    is_active = serializers.BooleanField(required=False)

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Tariff name cannot be blank.")
        return value


class TariffUpdateSerializer(StrictSerializer):
    name = serializers.CharField(required=False, max_length=250)
    category_id = serializers.UUIDField(required=False)
    description = serializers.CharField(required=False, allow_blank=True, max_length=4000)
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if not attrs:
            raise serializers.ValidationError("At least one field is required.")
        return attrs

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Tariff name cannot be blank.")
        return value


class TariffReadSerializer(serializers.ModelSerializer):
    category_code = serializers.CharField(source="category.code", read_only=True)
    category_name = serializers.CharField(source="category.name", read_only=True)
    created_by_id = serializers.IntegerField(read_only=True)
    updated_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Tariff
        fields = (
            "id",
            "code",
            "name",
            "category_id",
            "category_code",
            "category_name",
            "description",
            "is_active",
            "created_by_id",
            "updated_by_id",
            "created_at",
            "updated_at",
        )


class TariffVersionCreateSerializer(StrictSerializer):
    price_rial = serializers.IntegerField(min_value=0)
    valid_from = serializers.DateField()
    valid_to = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=4000)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        valid_to = attrs.get("valid_to")
        if valid_to is not None and valid_to < attrs["valid_from"]:
            raise serializers.ValidationError(
                {"valid_to": "Price end date cannot precede its start date."}
            )
        return attrs


class TariffVersionReadSerializer(serializers.ModelSerializer):
    tariff_code = serializers.CharField(source="tariff.code", read_only=True)
    tariff_name = serializers.CharField(source="tariff.name", read_only=True)
    created_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = TariffVersion
        fields = (
            "id",
            "tariff_id",
            "tariff_code",
            "tariff_name",
            "version_number",
            "price_rial",
            "valid_from",
            "valid_to",
            "notes",
            "created_by_id",
            "created_at",
        )
