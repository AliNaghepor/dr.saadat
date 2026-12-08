# Inventory ledger reconciliation

The inventory movement ledger is authoritative; `InventoryBalance` is a rebuildable projection maintained by PostgreSQL triggers.

`reconcile_inventory_balances()` performs a read-only comparison for every item/warehouse pair represented in either source. It detects quantity drift, movement-version drift, and missing balance projections. It returns structured discrepancies and never changes stock, inserts corrective movements, or bypasses the ledger.

A discrepancy is an operational incident, not an instruction to overwrite the projection. Investigate the movement history and trigger health first. Any repair must be a separately reviewed operation with an explicit audit trail. The check is suitable for a scheduled operational command or a protected health surface in a later task.

Local validation:
```powershell
./scripts/test-backend.ps1 -PytestArgs @('dr_saadat/apps/inventory/tests/test_inventory_reconciliation.py', 'dr_saadat/apps/inventory/tests/test_inventory_api.py', '-q')
./scripts/verify.ps1
./scripts/test-backend.ps1
```

These tests have not been executed by the implementation agent.
