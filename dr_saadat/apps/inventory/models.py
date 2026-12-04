"""Inventory catalogue, warehouse balances, and immutable stock ledger."""

import uuid
from typing import Any

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class InventoryUnit(models.Model):
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=80)
    decimal_places = models.PositiveSmallIntegerField(default=3)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("code",)
        constraints = [
            models.CheckConstraint(
                condition=Q(decimal_places__gte=0, decimal_places__lte=3),
                name="inv_unit_decimal_places_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"


class InventoryWarehouse(models.Model):
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=120)
    description = models.CharField(max_length=500, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_inventory_warehouses",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("code",)

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"


class InventoryItem(models.Model):
    code = models.CharField(max_length=80, unique=True)
    name = models.CharField(max_length=200)
    category_code = models.CharField(max_length=80)
    category_label = models.CharField(max_length=120, blank=True, default="")
    unit = models.ForeignKey(InventoryUnit, on_delete=models.PROTECT, related_name="items")
    reorder_threshold = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_inventory_items",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name", "pk")
        constraints = [
            models.CheckConstraint(
                condition=Q(reorder_threshold__gte=0),
                name="inv_item_reorder_threshold_nonnegative",
            ),
        ]
        indexes = [
            models.Index(fields=("category_code", "name"), name="inv_item_category_name_idx"),
            models.Index(fields=("is_active", "name"), name="inv_item_active_name_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"


class InventoryBalance(models.Model):
    """Rebuildable quantity projection, advanced only by the movement trigger."""

    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="balances")
    warehouse = models.ForeignKey(
        InventoryWarehouse, on_delete=models.PROTECT, related_name="balances"
    )
    current_quantity = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    source_movement_version = models.PositiveBigIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("warehouse__code", "item__code")
        constraints = [
            models.UniqueConstraint(
                fields=("item", "warehouse"), name="inv_balance_item_warehouse_uniq"
            ),
            models.CheckConstraint(
                condition=Q(current_quantity__gte=0),
                name="inv_balance_quantity_nonnegative",
            ),
        ]
        indexes = [
            models.Index(fields=("warehouse", "current_quantity"), name="inv_balance_wh_qty_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.item.code} @ {self.warehouse.code}: {self.current_quantity}"


class InventoryTransfer(models.Model):
    """Atomic paired movement between two warehouses for one inventory item."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="transfers")
    from_warehouse = models.ForeignKey(
        InventoryWarehouse, on_delete=models.PROTECT, related_name="outgoing_transfers"
    )
    to_warehouse = models.ForeignKey(
        InventoryWarehouse, on_delete=models.PROTECT, related_name="incoming_transfers"
    )
    quantity = models.DecimalField(max_digits=18, decimal_places=3)
    transfer_date = models.DateField()
    reason = models.CharField(max_length=1000)
    idempotency_key = models.UUIDField(unique=True)
    actor_label_snapshot = models.CharField(max_length=200)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="inventory_transfers",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-transfer_date", "-created_at", "-pk")
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="inv_transfer_quantity_positive",
            ),
            models.CheckConstraint(
                condition=~Q(from_warehouse=F("to_warehouse")),
                name="inv_transfer_warehouses_distinct",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.item.code}: {self.quantity} ({self.from_warehouse.code} → {self.to_warehouse.code})"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValueError("Inventory transfers are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValueError("Inventory transfers are append-only.")


class InventoryMovement(models.Model):
    class Kind(models.TextChoices):
        OPENING = "opening", "Opening balance"
        INBOUND = "inbound", "Inbound"
        OUTBOUND = "outbound", "Outbound"
        ADJUSTMENT = "adjustment", "Stock adjustment"
        CONSUMPTION = "consumption", "Treatment consumption"
        TRANSFER_OUT = "transfer_out", "Transfer out"
        TRANSFER_IN = "transfer_in", "Transfer in"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="movements")
    warehouse = models.ForeignKey(
        InventoryWarehouse, on_delete=models.PROTECT, related_name="movements"
    )
    kind = models.CharField(max_length=16, choices=Kind.choices)
    quantity = models.DecimalField(max_digits=18, decimal_places=3)
    signed_quantity = models.DecimalField(max_digits=18, decimal_places=3)
    movement_date = models.DateField()
    reason = models.CharField(max_length=1000)
    idempotency_key = models.UUIDField(unique=True)
    actor_label_snapshot = models.CharField(max_length=200)
    transfer = models.ForeignKey(
        InventoryTransfer,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="movements",
    )
    treatment_item = models.ForeignKey(
        "treatments.TreatmentItem",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="inventory_consumptions",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="inventory_movements",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-movement_date", "-created_at", "-pk")
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="inv_movement_quantity_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        kind__in=["opening", "inbound", "transfer_in"],
                        signed_quantity=F("quantity"),
                    )
                    | Q(
                        kind__in=["outbound", "consumption", "transfer_out"],
                        signed_quantity=-F("quantity"),
                    )
                    | Q(kind="adjustment", signed_quantity=F("quantity"))
                    | Q(kind="adjustment", signed_quantity=-F("quantity"))
                ),
                name="inv_movement_signed_quantity_matches_kind",
            ),
            models.CheckConstraint(
                condition=(
                    Q(kind="consumption", treatment_item__isnull=False)
                    | (~Q(kind="consumption") & Q(treatment_item__isnull=True))
                ),
                name="inv_movement_treatment_link_matches_kind",
            ),
            models.CheckConstraint(
                condition=(
                    Q(kind__in=["transfer_in", "transfer_out"], transfer__isnull=False)
                    | (~Q(kind__in=["transfer_in", "transfer_out"]) & Q(transfer__isnull=True))
                ),
                name="inv_movement_transfer_link_matches_kind",
            ),
            models.UniqueConstraint(
                fields=("transfer", "kind"),
                condition=Q(transfer__isnull=False),
                name="inv_transfer_movement_kind_uniq",
            ),
            models.UniqueConstraint(
                fields=("item", "treatment_item"),
                condition=Q(treatment_item__isnull=False),
                name="inv_treatment_item_consumption_once",
            ),
        ]
        indexes = [
            models.Index(
                fields=("item", "-movement_date", "-created_at"),
                name="inv_move_item_date_idx",
            ),
            models.Index(
                fields=("warehouse", "-movement_date", "-created_at"),
                name="inv_move_wh_date_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.kind}: {self.item.code} {self.signed_quantity} @ {self.warehouse.code}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValueError("Inventory movements are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValueError("Inventory movements are append-only.")
