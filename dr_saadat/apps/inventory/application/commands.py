"""Transactional inventory commands with immutable movements and locked balances."""

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from django.db import IntegrityError, transaction
from django.db.models import F, QuerySet

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.identity.application_reception import is_reception
from dr_saadat.apps.inventory.models import (
    InventoryBalance,
    InventoryItem,
    InventoryMovement,
    InventoryTransfer,
    InventoryUnit,
    InventoryWarehouse,
)
from dr_saadat.apps.patients.application.references import is_visible_patient
from dr_saadat.apps.treatments.models import TreatmentItem
from dr_saadat.apps.workdays.application.commands import assert_workday_open


def _actor_label(actor: Any) -> str:
    full_name = actor.get_full_name().strip()
    return (full_name or actor.get_username())[:200]


class InventoryInputInvalid(Exception):
    """Inventory command payload is invalid."""


class InventoryReferenceUnavailable(Exception):
    """An inventory or treatment reference is unavailable."""


class InventoryStateConflict(Exception):
    """The requested inventory transition conflicts with current state."""


def _validate_unit_precision(quantity: Decimal, unit: InventoryUnit) -> None:
    quantum = Decimal(1).scaleb(-unit.decimal_places)
    if quantity.quantize(quantum) != quantity:
        raise InventoryInputInvalid(
            f"Quantity supports at most {unit.decimal_places} decimal places for this unit."
        )


def _idempotent_result(
    *,
    key: UUID,
    item_id: int,
    warehouse_id: int,
    kind: str,
    quantity: Decimal,
    movement_date: date,
    reason: str,
    treatment_item_id: UUID | None,
    actor_id: int,
    signed_quantity: Decimal,
) -> InventoryMovement | None:
    existing = InventoryMovement.objects.filter(idempotency_key=key).first()
    if existing is None:
        return None
    same = (
        existing.item_id == item_id
        and existing.warehouse_id == warehouse_id
        and existing.kind == kind
        and existing.quantity == quantity
        and existing.movement_date == movement_date
        and existing.reason == reason
        and existing.treatment_item_id == treatment_item_id
        and existing.actor_id == actor_id
        and existing.signed_quantity == signed_quantity
    )
    if not same:
        raise InventoryStateConflict("Idempotency key was already used for a different movement.")
    return existing


@transaction.atomic
def create_inventory_unit(
    *, code: str, name: str, decimal_places: int, actor: Any
) -> InventoryUnit:
    try:
        unit = InventoryUnit.objects.create(
            code=code.strip().lower(),
            name=name.strip(),
            decimal_places=decimal_places,
        )
    except IntegrityError as exc:
        raise InventoryStateConflict("Unit code already exists.") from exc
    record_event(
        action="inventory.unit.created",
        module="inventory",
        actor=actor,
        object_type="InventoryUnit",
        object_id=str(unit.pk),
        after_data={"code": unit.code, "name": unit.name},
    )
    return unit


@transaction.atomic
def create_inventory_warehouse(
    *, code: str, name: str, description: str, actor: Any
) -> InventoryWarehouse:
    try:
        warehouse = InventoryWarehouse.objects.create(
            code=code.strip().lower(),
            name=name.strip(),
            description=description.strip(),
            created_by=actor,
        )
    except IntegrityError as exc:
        raise InventoryStateConflict("Warehouse code already exists.") from exc
    record_event(
        action="inventory.warehouse.created",
        module="inventory",
        actor=actor,
        object_type="InventoryWarehouse",
        object_id=str(warehouse.pk),
        after_data={"code": warehouse.code, "name": warehouse.name},
    )
    return warehouse


@transaction.atomic
def create_inventory_item(
    *,
    code: str,
    name: str,
    category_code: str,
    category_label: str,
    unit_id: int,
    reorder_threshold: Decimal,
    actor: Any,
    opening_warehouse_id: int | None = None,
    opening_quantity: Decimal = Decimal("0"),
    opening_date: date | None = None,
    opening_reason: str = "",
    opening_idempotency_key: UUID | None = None,
) -> InventoryItem:
    unit = InventoryUnit.objects.filter(pk=unit_id, is_active=True).first()
    if unit is None:
        raise InventoryReferenceUnavailable("Active inventory unit was not found.")
    _validate_unit_precision(reorder_threshold, unit)
    _validate_unit_precision(opening_quantity, unit)
    if opening_quantity > 0 and opening_warehouse_id is None:
        raise InventoryInputInvalid(
            "An opening warehouse is required for a positive opening balance."
        )
    if opening_quantity > 0:
        if opening_date is None or opening_idempotency_key is None:
            raise InventoryInputInvalid("Opening date and idempotency key are required.")
        assert_workday_open(opening_date)
    try:
        item = InventoryItem.objects.create(
            code=code.strip().upper(),
            name=name.strip(),
            category_code=category_code.strip().lower(),
            category_label=category_label.strip(),
            unit=unit,
            reorder_threshold=reorder_threshold,
            created_by=actor,
        )
    except IntegrityError as exc:
        raise InventoryStateConflict("Inventory item code already exists.") from exc

    if opening_quantity > 0:
        assert opening_date is not None and opening_idempotency_key is not None
        assert opening_warehouse_id is not None
        warehouse = InventoryWarehouse.objects.filter(
            pk=opening_warehouse_id, is_active=True
        ).first()
        if warehouse is None:
            raise InventoryReferenceUnavailable("Active opening warehouse was not found.")
        InventoryBalance.objects.create(item=item, warehouse=warehouse)
        try:
            with transaction.atomic():
                InventoryMovement.objects.create(
                    item=item,
                    warehouse=warehouse,
                    kind=InventoryMovement.Kind.OPENING,
                    quantity=opening_quantity,
                    signed_quantity=opening_quantity,
                    movement_date=opening_date,
                    reason=opening_reason.strip(),
                    idempotency_key=opening_idempotency_key,
                    actor_label_snapshot=_actor_label(actor),
                    actor=actor,
                )
        except IntegrityError as exc:
            raise InventoryStateConflict(
                "The opening movement conflicts with an existing ledger record."
            ) from exc
    record_event(
        action="inventory.item.created",
        module="inventory",
        actor=actor,
        object_type="InventoryItem",
        object_id=str(item.pk),
        after_data={
            "code": item.code,
            "name": item.name,
            "unit": unit.code,
            "opening_quantity": str(opening_quantity),
            "opening_warehouse_id": str(opening_warehouse_id) if opening_warehouse_id else None,
        },
    )
    return item


@transaction.atomic
def update_inventory_item(item_id: int, *, values: dict[str, Any], actor: Any) -> InventoryItem:
    item = InventoryItem.objects.select_for_update().filter(pk=item_id, is_active=True).first()
    if item is None:
        raise InventoryReferenceUnavailable("Active inventory item was not found.")
    before = {
        "code": item.code,
        "name": item.name,
        "category_code": item.category_code,
        "unit_id": str(item.unit_id),
        "reorder_threshold": str(item.reorder_threshold),
    }
    for field in ("code", "name", "category_code", "category_label", "reorder_threshold"):
        if field in values:
            setattr(item, field, values[field])
    if "code" in values:
        item.code = item.code.strip().upper()
    if "name" in values:
        item.name = item.name.strip()
    if "category_code" in values:
        item.category_code = item.category_code.strip().lower()
    if "unit_id" in values:
        unit = InventoryUnit.objects.filter(pk=values["unit_id"], is_active=True).first()
        if unit is None:
            raise InventoryReferenceUnavailable("Active inventory unit was not found.")
        if unit.pk != item.unit_id and item.movements.exists():
            raise InventoryStateConflict(
                "An inventory item's unit cannot change after its first stock movement."
            )
        item.unit = unit
    _validate_unit_precision(item.reorder_threshold, item.unit)
    try:
        item.save()
    except IntegrityError as exc:
        raise InventoryStateConflict("Inventory item code already exists.") from exc
    record_event(
        action="inventory.item.updated",
        module="inventory",
        actor=actor,
        object_type="InventoryItem",
        object_id=str(item.pk),
        before_data=before,
        after_data={
            "code": item.code,
            "name": item.name,
            "category_code": item.category_code,
            "unit_id": str(item.unit_id),
            "reorder_threshold": str(item.reorder_threshold),
        },
    )
    return item


@transaction.atomic
def deactivate_inventory_item(item_id: int, *, actor: Any) -> InventoryItem:
    item = InventoryItem.objects.select_for_update().filter(pk=item_id, is_active=True).first()
    if item is None:
        raise InventoryReferenceUnavailable("Active inventory item was not found.")
    if item.balances.filter(current_quantity__gt=0).exists():
        raise InventoryStateConflict("An item with stock cannot be deactivated.")
    item.is_active = False
    item.save(update_fields=["is_active", "updated_at"])
    record_event(
        action="inventory.item.deactivated",
        module="inventory",
        actor=actor,
        object_type="InventoryItem",
        object_id=str(item.pk),
        after_data={"code": item.code},
    )
    return item


@transaction.atomic
def record_stock_movement(
    *,
    item_id: int,
    warehouse_id: int,
    kind: str,
    quantity: Decimal,
    movement_date: date,
    reason: str,
    idempotency_key: UUID,
    actor: Any,
    treatment_item_id: UUID | None = None,
    adjustment_direction: str | None = None,
) -> InventoryMovement:
    if kind not in {
        InventoryMovement.Kind.INBOUND,
        InventoryMovement.Kind.OUTBOUND,
        InventoryMovement.Kind.CONSUMPTION,
        InventoryMovement.Kind.ADJUSTMENT,
    }:
        raise InventoryInputInvalid("Unsupported inventory movement kind.")
    if kind == InventoryMovement.Kind.ADJUSTMENT:
        if adjustment_direction not in {"increase", "decrease"}:
            raise InventoryInputInvalid(
                "An adjustment direction of increase or decrease is required."
            )
        if treatment_item_id is not None:
            raise InventoryInputInvalid("Adjustments cannot reference a treatment item.")
    elif adjustment_direction is not None:
        raise InventoryInputInvalid("Adjustment direction is only valid for adjustments.")

    signed = (
        quantity
        if kind == InventoryMovement.Kind.INBOUND
        or (kind == InventoryMovement.Kind.ADJUSTMENT and adjustment_direction == "increase")
        else -quantity
    )
    existing = _idempotent_result(
        key=idempotency_key,
        item_id=item_id,
        warehouse_id=warehouse_id,
        kind=kind,
        quantity=quantity,
        movement_date=movement_date,
        reason=reason,
        treatment_item_id=treatment_item_id,
        actor_id=actor.pk,
        signed_quantity=signed,
    )
    if existing is not None:
        return existing
    assert_workday_open(movement_date)

    item = InventoryItem.objects.select_for_update().filter(pk=item_id, is_active=True).first()
    if item is None:
        raise InventoryReferenceUnavailable("Active inventory item was not found.")
    _validate_unit_precision(quantity, item.unit)
    warehouse = (
        InventoryWarehouse.objects.select_for_update()
        .filter(pk=warehouse_id, is_active=True)
        .first()
    )
    if warehouse is None:
        raise InventoryReferenceUnavailable("Active inventory warehouse was not found.")

    balance, _ = InventoryBalance.objects.get_or_create(item=item, warehouse=warehouse)
    balance = InventoryBalance.objects.select_for_update().get(pk=balance.pk)
    if signed < 0 and balance.current_quantity < quantity:
        raise InventoryStateConflict("Insufficient stock; negative inventory is not allowed.")

    try:
        with transaction.atomic():
            movement = InventoryMovement.objects.create(
                item=item,
                warehouse=warehouse,
                kind=kind,
                quantity=quantity,
                signed_quantity=signed,
                movement_date=movement_date,
                reason=reason.strip(),
                idempotency_key=idempotency_key,
                actor_label_snapshot=_actor_label(actor),
                treatment_item_id=treatment_item_id,
                actor=actor,
            )
    except IntegrityError as exc:
        existing = _idempotent_result(
            key=idempotency_key,
            item_id=item_id,
            warehouse_id=warehouse_id,
            kind=kind,
            quantity=quantity,
            movement_date=movement_date,
            reason=reason,
            treatment_item_id=treatment_item_id,
            actor_id=actor.pk,
            signed_quantity=signed,
        )
        if existing is not None:
            return existing
        if (
            treatment_item_id
            and InventoryMovement.objects.filter(
                item=item, treatment_item_id=treatment_item_id
            ).exists()
        ):
            raise InventoryStateConflict(
                "This material has already been consumed for the treatment item."
            ) from exc
        raise InventoryStateConflict(
            "The stock movement conflicts with an existing ledger record."
        ) from exc

    record_event(
        action=(
            "inventory.stock.adjusted"
            if kind == InventoryMovement.Kind.ADJUSTMENT
            else "inventory.stock_movement.recorded"
        ),
        module="inventory",
        actor=actor,
        object_type="InventoryMovement",
        object_id=str(movement.pk),
        after_data={
            "item_id": str(item.pk),
            "warehouse_id": str(warehouse.pk),
            "kind": kind,
            "quantity": str(quantity),
            "signed_quantity": str(signed),
            "adjustment_direction": adjustment_direction,
            "treatment_item_id": str(treatment_item_id) if treatment_item_id else None,
            "idempotency_key": str(idempotency_key),
        },
    )
    return movement


@transaction.atomic
def transfer_stock_between_warehouses(
    *,
    item_id: int,
    from_warehouse_id: int,
    to_warehouse_id: int,
    quantity: Decimal,
    transfer_date: date,
    reason: str,
    idempotency_key: UUID,
    actor: Any,
) -> InventoryTransfer:
    if from_warehouse_id == to_warehouse_id:
        raise InventoryInputInvalid("Source and destination warehouses must be different.")

    existing = InventoryTransfer.objects.filter(idempotency_key=idempotency_key).first()
    if existing is not None:
        same = (
            existing.item_id == item_id
            and existing.from_warehouse_id == from_warehouse_id
            and existing.to_warehouse_id == to_warehouse_id
            and existing.quantity == quantity
            and existing.transfer_date == transfer_date
            and existing.reason == reason
            and existing.actor_id == actor.pk
        )
        if not same:
            raise InventoryStateConflict(
                "Idempotency key was already used for a different transfer."
            )
        return existing

    assert_workday_open(transfer_date)
    item = InventoryItem.objects.select_for_update().filter(pk=item_id, is_active=True).first()
    if item is None:
        raise InventoryReferenceUnavailable("Active inventory item was not found.")
    _validate_unit_precision(quantity, item.unit)

    warehouse_ids = sorted((from_warehouse_id, to_warehouse_id), key=str)
    warehouses = list(
        InventoryWarehouse.objects.select_for_update()
        .filter(pk__in=warehouse_ids, is_active=True)
        .order_by("pk")
    )
    if len(warehouses) != 2:
        raise InventoryReferenceUnavailable("Both warehouses must exist and be active.")

    for warehouse in warehouses:
        InventoryBalance.objects.get_or_create(item=item, warehouse=warehouse)
    balances = {
        balance.warehouse_id: balance
        for balance in InventoryBalance.objects.select_for_update()
        .filter(item=item, warehouse_id__in=warehouse_ids)
        .order_by("warehouse_id")
    }
    source_balance = balances[from_warehouse_id]
    if source_balance.current_quantity < quantity:
        raise InventoryStateConflict("Insufficient stock in the source warehouse.")

    try:
        with transaction.atomic():
            transfer = InventoryTransfer.objects.create(
                item=item,
                from_warehouse_id=from_warehouse_id,
                to_warehouse_id=to_warehouse_id,
                quantity=quantity,
                transfer_date=transfer_date,
                reason=reason.strip(),
                idempotency_key=idempotency_key,
                actor_label_snapshot=_actor_label(actor),
                actor=actor,
            )
    except IntegrityError as exc:
        existing = InventoryTransfer.objects.filter(idempotency_key=idempotency_key).first()
        if existing is not None:
            same = (
                existing.item_id == item_id
                and existing.from_warehouse_id == from_warehouse_id
                and existing.to_warehouse_id == to_warehouse_id
                and existing.quantity == quantity
                and existing.transfer_date == transfer_date
                and existing.reason == reason
                and existing.actor_id == actor.pk
            )
            if same:
                return existing
            raise InventoryStateConflict(
                "Idempotency key was already used for a different transfer."
            ) from exc
        raise InventoryStateConflict(
            "The transfer conflicts with an existing ledger record."
        ) from exc

    InventoryMovement.objects.create(
        item=item,
        warehouse_id=from_warehouse_id,
        kind=InventoryMovement.Kind.TRANSFER_OUT,
        quantity=quantity,
        signed_quantity=-quantity,
        movement_date=transfer_date,
        reason=reason.strip(),
        idempotency_key=uuid4(),
        actor_label_snapshot=_actor_label(actor),
        transfer=transfer,
        actor=actor,
    )
    InventoryMovement.objects.create(
        item=item,
        warehouse_id=to_warehouse_id,
        kind=InventoryMovement.Kind.TRANSFER_IN,
        quantity=quantity,
        signed_quantity=quantity,
        movement_date=transfer_date,
        reason=reason.strip(),
        idempotency_key=uuid4(),
        actor_label_snapshot=_actor_label(actor),
        transfer=transfer,
        actor=actor,
    )
    record_event(
        action="inventory.stock.transferred",
        module="inventory",
        actor=actor,
        object_type="InventoryTransfer",
        object_id=str(transfer.pk),
        after_data={
            "item_id": str(item.pk),
            "from_warehouse_id": str(from_warehouse_id),
            "to_warehouse_id": str(to_warehouse_id),
            "quantity": str(quantity),
            "idempotency_key": str(idempotency_key),
        },
    )
    return transfer


@transaction.atomic
def consume_material_for_treatment(
    *,
    treatment_item_id: UUID,
    item_id: int,
    warehouse_id: int,
    quantity: Decimal,
    movement_date: date,
    reason: str,
    idempotency_key: UUID,
    actor: Any,
) -> InventoryMovement:
    treatment = TreatmentItem.objects.select_for_update().filter(pk=treatment_item_id).first()
    if treatment is None:
        raise InventoryReferenceUnavailable("Treatment item was not found.")
    if is_reception(actor) and treatment.hidden_from_reception:
        raise InventoryReferenceUnavailable("Treatment item was not found.")
    if not is_visible_patient(treatment.session.patient_id):
        raise InventoryReferenceUnavailable("Treatment patient was not found.")
    assert_workday_open(movement_date)
    if treatment.status != TreatmentItem.Status.COMPLETED or treatment.insurance_only:
        raise InventoryStateConflict(
            "Material consumption requires a completed, non-insurance-only treatment item."
        )
    return record_stock_movement(
        item_id=item_id,
        warehouse_id=warehouse_id,
        kind=InventoryMovement.Kind.CONSUMPTION,
        quantity=quantity,
        movement_date=movement_date,
        reason=reason,
        idempotency_key=idempotency_key,
        actor=actor,
        treatment_item_id=treatment_item_id,
    )


def list_inventory_balances(
    *,
    item_id: int | None = None,
    warehouse_id: int | None = None,
    low_stock_only: bool = False,
    stock_state: str | None = None,
) -> QuerySet[InventoryBalance]:
    balances = InventoryBalance.objects.select_related("item", "item__unit", "warehouse").filter(
        item__is_active=True,
        warehouse__is_active=True,
    )
    if item_id:
        balances = balances.filter(item_id=item_id)
    if warehouse_id:
        balances = balances.filter(warehouse_id=warehouse_id)
    if low_stock_only:
        balances = balances.filter(
            item__reorder_threshold__gt=0,
            current_quantity__lte=F("item__reorder_threshold"),
        )
    if stock_state == "low":
        balances = balances.filter(
            current_quantity__gt=0,
            item__reorder_threshold__gt=0,
            current_quantity__lte=F("item__reorder_threshold"),
        )
    elif stock_state == "depleted":
        balances = balances.filter(current_quantity=0)
    return balances.order_by("warehouse__code", "item__name", "pk")


def list_inventory_movements(
    *,
    item_id: int | None = None,
    warehouse_id: int | None = None,
    kind: str | None = None,
) -> QuerySet[InventoryMovement]:
    movements = InventoryMovement.objects.select_related(
        "item", "warehouse", "actor", "treatment_item"
    )
    if item_id:
        movements = movements.filter(item_id=item_id)
    if warehouse_id:
        movements = movements.filter(warehouse_id=warehouse_id)
    if kind:
        movements = movements.filter(kind=kind)
    return movements
