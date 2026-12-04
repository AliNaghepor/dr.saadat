"""Input and read serializers for the inventory API."""

from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from rest_framework import serializers

from dr_saadat.apps.inventory.models import (
    InventoryBalance,
    InventoryItem,
    InventoryMovement,
    InventoryUnit,
    InventoryWarehouse,
)


class StrictSerializer(serializers.Serializer):
    """Reject unknown and read-only input fields instead of silently ignoring them."""

    def to_internal_value(self, data: Any) -> dict[str, Any]:
        if isinstance(data, Mapping):
            writable = {field.field_name for field in self._writable_fields}
            unknown = set(data) - writable
            if unknown:
                raise serializers.ValidationError(
                    {"fields": f"Unsupported fields: {', '.join(sorted(unknown))}."}
                )
        return super().to_internal_value(data)


class StrictModelSerializer(serializers.ModelSerializer):
    """Model serializer with the same explicit input allowlist."""

    def to_internal_value(self, data: Any) -> dict[str, Any]:
        if isinstance(data, Mapping):
            writable = {field.field_name for field in self._writable_fields}
            unknown = set(data) - writable
            if unknown:
                raise serializers.ValidationError(
                    {"fields": f"Unsupported fields: {', '.join(sorted(unknown))}."}
                )
        return super().to_internal_value(data)


class InventoryUnitSerializer(StrictModelSerializer):
    code = serializers.RegexField(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$", max_length=32)
    decimal_places = serializers.IntegerField(min_value=0, max_value=3)

    class Meta:
        model = InventoryUnit
        fields = ("id", "code", "name", "decimal_places", "is_active", "created_at")
        read_only_fields = ("id", "is_active", "created_at")


class InventoryWarehouseSerializer(StrictModelSerializer):
    code = serializers.RegexField(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$", max_length=32)

    class Meta:
        model = InventoryWarehouse
        fields = ("id", "code", "name", "description", "is_active", "created_at")
        read_only_fields = ("id", "is_active", "created_at")


class InventoryItemReadSerializer(StrictModelSerializer):
    unit_code = serializers.CharField(source="unit.code", read_only=True)
    unit_name = serializers.CharField(source="unit.name", read_only=True)

    class Meta:
        model = InventoryItem
        fields = (
            "id",
            "code",
            "name",
            "category_code",
            "category_label",
            "unit",
            "unit_code",
            "unit_name",
            "reorder_threshold",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class InventoryItemCreateSerializer(StrictSerializer):
    code = serializers.RegexField(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,79}$", max_length=80)
    name = serializers.CharField(min_length=2, max_length=200, trim_whitespace=True)
    category_code = serializers.CharField(min_length=1, max_length=80)
    category_label = serializers.CharField(
        max_length=120, required=False, allow_blank=True, default=""
    )
    unit_id = serializers.IntegerField(min_value=1)
    reorder_threshold = serializers.DecimalField(
        max_digits=18, decimal_places=3, min_value=0, default=Decimal("0")
    )
    opening_warehouse_id = serializers.IntegerField(min_value=1, required=False)
    opening_quantity = serializers.DecimalField(
        max_digits=18, decimal_places=3, min_value=0, required=False, default=Decimal("0")
    )
    opening_date = serializers.DateField(required=False)
    opening_reason = serializers.CharField(
        max_length=1000, required=False, allow_blank=True, default=""
    )
    opening_idempotency_key = serializers.UUIDField(required=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["opening_quantity"] > 0:
            required = ("opening_warehouse_id", "opening_date", "opening_idempotency_key")
            missing = [field for field in required if field not in attrs]
            if missing:
                raise serializers.ValidationError(
                    {
                        field: "This field is required when opening_quantity is positive."
                        for field in missing
                    }
                )
            if len(attrs["opening_reason"].strip()) < 3:
                raise serializers.ValidationError(
                    {"opening_reason": "A reason of at least 3 characters is required."}
                )
        elif (
            any(
                field in attrs
                for field in ("opening_warehouse_id", "opening_date", "opening_idempotency_key")
            )
            or attrs["opening_reason"]
        ):
            raise serializers.ValidationError(
                {"opening_quantity": "Opening details require a positive opening quantity."}
            )
        return attrs


class InventoryItemUpdateSerializer(StrictSerializer):
    code = serializers.RegexField(
        r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,79}$", max_length=80, required=False
    )
    name = serializers.CharField(min_length=2, max_length=200, required=False)
    category_code = serializers.CharField(min_length=1, max_length=80, required=False)
    category_label = serializers.CharField(max_length=120, allow_blank=True, required=False)
    unit_id = serializers.IntegerField(min_value=1, required=False)
    reorder_threshold = serializers.DecimalField(
        max_digits=18, decimal_places=3, min_value=0, required=False
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if not attrs:
            raise serializers.ValidationError("At least one metadata field is required.")
        return attrs


class InventoryMovementCreateSerializer(StrictSerializer):
    item_id = serializers.IntegerField(min_value=1)
    warehouse_id = serializers.IntegerField(min_value=1)
    kind = serializers.ChoiceField(
        choices=(InventoryMovement.Kind.INBOUND, InventoryMovement.Kind.OUTBOUND)
    )
    quantity = serializers.DecimalField(
        max_digits=18, decimal_places=3, min_value=0, max_value=None
    )
    movement_date = serializers.DateField()
    reason = serializers.CharField(min_length=3, max_length=1000)
    idempotency_key = serializers.UUIDField()

    def validate_quantity(self, value: Decimal) -> Decimal:
        if value <= 0:
            raise serializers.ValidationError("Quantity must be greater than zero.")
        return value


class InventoryAdjustmentCreateSerializer(StrictSerializer):
    item_id = serializers.IntegerField(min_value=1)
    warehouse_id = serializers.IntegerField(min_value=1)
    direction = serializers.ChoiceField(choices=("increase", "decrease"))
    quantity = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0)
    movement_date = serializers.DateField()
    reason = serializers.CharField(min_length=3, max_length=1000)
    idempotency_key = serializers.UUIDField()

    def validate_quantity(self, value: Decimal) -> Decimal:
        if value <= 0:
            raise serializers.ValidationError("Quantity must be greater than zero.")
        return value


class InventoryTransferCreateSerializer(StrictSerializer):
    item_id = serializers.IntegerField(min_value=1)
    from_warehouse_id = serializers.IntegerField(min_value=1)
    to_warehouse_id = serializers.IntegerField(min_value=1)
    quantity = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0)
    transfer_date = serializers.DateField()
    reason = serializers.CharField(min_length=3, max_length=1000)
    idempotency_key = serializers.UUIDField()

    def validate_quantity(self, value: Decimal) -> Decimal:
        if value <= 0:
            raise serializers.ValidationError("Quantity must be greater than zero.")
        return value


class TreatmentConsumptionCreateSerializer(StrictSerializer):
    treatment_item_id = serializers.UUIDField()
    item_id = serializers.IntegerField(min_value=1)
    warehouse_id = serializers.IntegerField(min_value=1)
    quantity = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0)
    movement_date = serializers.DateField()
    reason = serializers.CharField(min_length=3, max_length=1000)
    idempotency_key = serializers.UUIDField()

    def validate_quantity(self, value: Decimal) -> Decimal:
        if value <= 0:
            raise serializers.ValidationError("Quantity must be greater than zero.")
        return value


class InventoryBalanceSerializer(StrictModelSerializer):
    item_code = serializers.CharField(source="item.code", read_only=True)
    item_name = serializers.CharField(source="item.name", read_only=True)
    unit_code = serializers.CharField(source="item.unit.code", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    below_reorder_threshold = serializers.SerializerMethodField()

    class Meta:
        model = InventoryBalance
        fields = (
            "id",
            "item",
            "item_code",
            "item_name",
            "unit_code",
            "warehouse",
            "warehouse_code",
            "current_quantity",
            "source_movement_version",
            "below_reorder_threshold",
            "updated_at",
        )

    def get_below_reorder_threshold(self, obj: InventoryBalance) -> bool:
        return obj.item.reorder_threshold > 0 and obj.current_quantity <= obj.item.reorder_threshold


class InventoryMovementReadSerializer(StrictModelSerializer):
    item_code = serializers.CharField(source="item.code", read_only=True)
    item_name = serializers.CharField(source="item.name", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    actor_username = serializers.CharField(source="actor.username", read_only=True)
    actor_label_snapshot = serializers.CharField(read_only=True)
    treatment_item_id = serializers.UUIDField(read_only=True)
    transfer_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = InventoryMovement
        fields = (
            "id",
            "item",
            "item_code",
            "item_name",
            "warehouse",
            "warehouse_code",
            "kind",
            "quantity",
            "signed_quantity",
            "movement_date",
            "reason",
            "idempotency_key",
            "treatment_item_id",
            "transfer_id",
            "actor_username",
            "actor_label_snapshot",
            "created_at",
        )
        read_only_fields = fields
