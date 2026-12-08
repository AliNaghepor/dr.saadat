"""Read-only reconciliation between the immutable stock ledger and balance projections."""

from dataclasses import dataclass
from decimal import Decimal

from django.db.models import Count, Sum

from dr_saadat.apps.inventory.models import InventoryBalance, InventoryMovement


@dataclass(frozen=True, slots=True)
class InventoryBalanceDiscrepancy:
    item_id: int
    warehouse_id: int
    ledger_quantity: Decimal
    projected_quantity: Decimal | None
    ledger_movement_count: int
    projected_movement_version: int | None

    @property
    def quantity_matches(self) -> bool:
        return self.projected_quantity == self.ledger_quantity

    @property
    def version_matches(self) -> bool:
        return self.projected_movement_version == self.ledger_movement_count


def reconcile_inventory_balances() -> list[InventoryBalanceDiscrepancy]:
    """Return every ledger/projection mismatch without mutating stock or its history.

    The ledger is authoritative. This function deliberately does not repair balances:
    PostgreSQL triggers own projection updates and any drift must be investigated before
    a separately approved repair is applied.
    """
    ledger_rows = InventoryMovement.objects.values("item_id", "warehouse_id").annotate(
        ledger_quantity=Sum("signed_quantity"),
        movement_count=Count("pk"),
    )
    expected = {
        (row["item_id"], row["warehouse_id"]): (
            row["ledger_quantity"] or Decimal("0"),
            row["movement_count"],
        )
        for row in ledger_rows
    }
    balances = {
        (row.item_id, row.warehouse_id): row
        for row in InventoryBalance.objects.all().only(
            "item_id", "warehouse_id", "current_quantity", "source_movement_version"
        )
    }

    discrepancies: list[InventoryBalanceDiscrepancy] = []
    for item_id, warehouse_id in sorted(set(expected) | set(balances)):
        ledger_quantity, movement_count = expected.get(
            (item_id, warehouse_id), (Decimal("0"), 0)
        )
        balance = balances.get((item_id, warehouse_id))
        projected_quantity = balance.current_quantity if balance else None
        projected_version = balance.source_movement_version if balance else None
        if (
            projected_quantity != ledger_quantity
            or projected_version != movement_count
            or projected_quantity is None
        ):
            discrepancies.append(
                InventoryBalanceDiscrepancy(
                    item_id=item_id,
                    warehouse_id=warehouse_id,
                    ledger_quantity=ledger_quantity,
                    projected_quantity=projected_quantity,
                    ledger_movement_count=movement_count,
                    projected_movement_version=projected_version,
                )
            )
    return discrepancies
