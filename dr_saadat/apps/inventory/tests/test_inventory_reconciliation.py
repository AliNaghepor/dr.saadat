"""Read-only inventory ledger reconciliation tests."""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest

from dr_saadat.apps.inventory.application.reconciliation import reconcile_inventory_balances
from dr_saadat.apps.inventory.models import InventoryBalance

from .test_inventory_api import _admin, _catalog


@pytest.mark.django_db
def test_reconciliation_reports_no_drift_for_a_valid_ledger() -> None:
    _, client = _admin()
    _, warehouse, item = _catalog(client, opening="7.500")
    response = client.post(
        "/api/v1/inventory/movements/",
        {
            "item_id": item["id"],
            "warehouse_id": warehouse["id"],
            "kind": "inbound",
            "quantity": "1.250",
            "movement_date": date.today().isoformat(),
            "reason": "Reconciliation fixture delivery",
            "idempotency_key": str(uuid4()),
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    assert reconcile_inventory_balances() == []


@pytest.mark.django_db
def test_reconciliation_detects_projection_drift_without_mutating_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, client = _admin()
    _, warehouse, item = _catalog(client, opening="7.500")
    balance = InventoryBalance.objects.get(item_id=item["id"], warehouse_id=warehouse["id"])
    simulated_projection = SimpleNamespace(
        item_id=balance.item_id,
        warehouse_id=balance.warehouse_id,
        current_quantity=Decimal("6.500"),
        source_movement_version=0,
    )
    rows = SimpleNamespace(only=lambda *fields: [simulated_projection])
    monkeypatch.setattr(InventoryBalance.objects, "all", lambda: rows)

    discrepancies = reconcile_inventory_balances()

    assert len(discrepancies) == 1
    discrepancy = discrepancies[0]
    assert discrepancy.item_id == int(item["id"])
    assert discrepancy.warehouse_id == int(warehouse["id"])
    assert discrepancy.ledger_quantity == Decimal("7.500")
    assert discrepancy.projected_quantity == Decimal("6.500")
    assert discrepancy.ledger_movement_count == 1
    assert discrepancy.projected_movement_version == 0
    assert simulated_projection.current_quantity == Decimal("6.500")
    assert simulated_projection.source_movement_version == 0
