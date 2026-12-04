# Inventory domain

The inventory module keeps the catalogue separate from stock movements. Units and warehouses are explicit records; items carry a reorder threshold and unit reference. Stock is tracked per item and warehouse.

## Invariants

- InventoryMovement is an append-only ledger. Stock adjustments are compensating entries with an explicit increase/decrease direction, mandatory reason, idempotency key, actor snapshot, and a dedicated permission; ledger rows are never edited or deleted.
- InventoryBalance is a rebuildable projection. PostgreSQL advances it only from the movement-insert trigger; application code cannot write a non-zero opening projection or mutate it directly.
- Opening stock is a formal opening movement created atomically with the item and its warehouse balance.
- Inbound, outbound, stock adjustments, warehouse transfers, and treatment-consumption movements are atomic with their projection update. Item and balance rows are locked, and the database trigger independently rejects negative stock.
- Movement idempotency keys are unique. Replaying the same key and payload returns the original movement; reusing a key with a different payload conflicts.
- Quantity precision is bounded by the selected unit (0–3 decimal places).
- Treatment consumption is explicit, linked to one completed non-insurance-only TreatmentItem, and cannot be recorded twice for the same item/treatment pair. Treatment completion does not automatically deduct stock because no approved bill-of-materials/recipe mapping exists yet.

## API

- GET|POST /api/v1/inventory/units/
- GET|POST /api/v1/inventory/warehouses/
- GET|POST /api/v1/inventory/items/
- PATCH /api/v1/inventory/items/{item_id}/
- POST /api/v1/inventory/items/{item_id}/ (soft deactivation; only at zero stock)
- GET /api/v1/inventory/balances/
- GET|POST /api/v1/inventory/movements/
- POST /api/v1/inventory/adjustments/ (permissioned increase/decrease adjustment)
- POST /api/v1/inventory/transfers/ (one atomic outbound/inbound pair)
- POST /api/v1/inventory/treatment-consumptions/

Read, catalogue management, warehouse management, stock receipt, stock issue, stock adjustment, transfer, and treatment consumption use separate permission codes registered by migrations 0001 and 0002.

Stock adjustments are compensating ledger entries. An increase records a positive signed quantity; a decrease records a negative signed quantity and is rejected if it would make the warehouse balance negative. Replays must match the original direction as well as the full movement payload. The target Django project also has no authoritative workday aggregate yet, so inventory writes are not currently blocked by day-close state; wire that guard only after the DAY workday model and policy are implemented.
