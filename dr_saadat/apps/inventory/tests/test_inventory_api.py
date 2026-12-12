"""Inventory catalogue, immutable ledger, and treatment-consumption API tests."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Barrier
from typing import Any
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.db import DatabaseError, close_old_connections, connection, transaction
from rest_framework.test import APIClient

from dr_saadat.apps.audit.models.event import AuditEvent
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.inventory.application.commands import transfer_stock_between_warehouses
from dr_saadat.apps.inventory.models import (
    InventoryBalance,
    InventoryItem,
    InventoryMovement,
    InventoryTransfer,
    InventoryUnit,
)
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.treatments.models import TreatmentItem, TreatmentSession

User = get_user_model()


def _admin() -> tuple[Any, APIClient]:
    count = User.objects.count() + 1
    user = User.objects.create_superuser(
        username=f"inventory-admin-{count}",
        email=f"inventory-admin-{count}@example.test",
        password="Strong-test-password-123",
    )
    IdentityProfile.objects.create(user=user)
    client = APIClient()
    client.force_authenticate(user=user)
    return user, client


def _catalog(client: APIClient, *, opening: str = "0.000") -> tuple[dict, dict, dict]:
    unit = client.post(
        "/api/v1/inventory/units/",
        {"code": "g", "name": "Gram", "decimal_places": 3},
        format="json",
    )
    assert unit.status_code == 201, unit.data
    warehouse = client.post(
        "/api/v1/inventory/warehouses/",
        {"code": "main", "name": "Main warehouse"},
        format="json",
    )
    assert warehouse.status_code == 201, warehouse.data
    payload = {
        "code": f"ITEM-{InventoryItem.objects.count() + 1}",
        "name": "Dental composite",
        "category_code": "materials",
        "unit_id": unit.data["id"],
        "reorder_threshold": "2.000",
        "opening_quantity": opening,
    }
    if Decimal(opening) > 0:
        payload.update(
            {
                "opening_warehouse_id": warehouse.data["id"],
                "opening_date": date.today().isoformat(),
                "opening_reason": "Initial verified stock",
                "opening_idempotency_key": str(uuid4()),
            }
        )
    item = client.post("/api/v1/inventory/items/", payload, format="json")
    assert item.status_code == 201, item.data
    return unit.data, warehouse.data, item.data


@pytest.mark.django_db
def test_catalogue_and_opening_balance_create_an_immutable_ledger_entry() -> None:
    actor, client = _admin()
    _, warehouse, item = _catalog(client, opening="12.000")

    balance = InventoryBalance.objects.get(item_id=item["id"], warehouse_id=warehouse["id"])
    movement = InventoryMovement.objects.get(item_id=item["id"])

    assert balance.current_quantity == Decimal("12.000")
    assert balance.source_movement_version == 1
    assert movement.kind == InventoryMovement.Kind.OPENING
    assert movement.signed_quantity == Decimal("12.000")
    assert movement.actor_label_snapshot == actor.get_username()


@pytest.mark.django_db
def test_item_creation_requires_opening_context_for_positive_quantity() -> None:
    _, client = _admin()
    unit, _, _ = _catalog(client)
    response = client.post(
        "/api/v1/inventory/items/",
        {
            "code": "BAD-OPEN",
            "name": "Invalid opening item",
            "category_code": "materials",
            "unit_id": unit["id"],
            "opening_quantity": "1.000",
        },
        format="json",
    )
    assert response.status_code == 400
    assert not InventoryItem.objects.filter(code="BAD-OPEN").exists()


@pytest.mark.django_db
def test_inbound_outbound_movements_are_atomic_and_idempotent() -> None:
    _, client = _admin()
    _, warehouse, item = _catalog(client, opening="10.000")
    key = str(uuid4())
    payload = {
        "item_id": item["id"],
        "warehouse_id": warehouse["id"],
        "kind": "inbound",
        "quantity": "3.000",
        "movement_date": date.today().isoformat(),
        "reason": "Supplier delivery",
        "idempotency_key": key,
    }
    first = client.post("/api/v1/inventory/movements/", payload, format="json")
    replay = client.post("/api/v1/inventory/movements/", payload, format="json")
    assert first.status_code == 201, first.data
    assert replay.status_code == 201, replay.data
    assert first.data["id"] == replay.data["id"]
    balance = InventoryBalance.objects.get(item_id=item["id"], warehouse_id=warehouse["id"])
    assert balance.current_quantity == Decimal("13.000")
    assert balance.source_movement_version == 2

    payload.update(
        {
            "kind": "outbound",
            "quantity": "4.000",
            "reason": "Used for clinic supplies",
            "idempotency_key": str(uuid4()),
        }
    )
    outbound = client.post("/api/v1/inventory/movements/", payload, format="json")
    assert outbound.status_code == 201, outbound.data
    balance.refresh_from_db()
    assert balance.current_quantity == Decimal("9.000")
    assert balance.source_movement_version == 3


@pytest.mark.django_db
def test_stock_adjustments_support_increase_decrease_and_idempotent_replay() -> None:
    _, client = _admin()
    _, warehouse, item = _catalog(client, opening="5.000")
    payload = {
        "item_id": item["id"],
        "warehouse_id": warehouse["id"],
        "direction": "increase",
        "quantity": "2.500",
        "movement_date": date.today().isoformat(),
        "reason": "Physical count found additional stock",
        "idempotency_key": str(uuid4()),
    }
    increased = client.post("/api/v1/inventory/adjustments/", payload, format="json")
    replay = client.post("/api/v1/inventory/adjustments/", payload, format="json")
    assert increased.status_code == 201, increased.data
    assert replay.status_code == 201, replay.data
    assert increased.data["id"] == replay.data["id"]
    assert increased.data["kind"] == InventoryMovement.Kind.ADJUSTMENT
    assert increased.data["signed_quantity"] == "2.500"
    opposite_direction = {**payload, "direction": "decrease"}
    conflict = client.post("/api/v1/inventory/adjustments/", opposite_direction, format="json")
    assert conflict.status_code == 409

    payload.update(
        {
            "direction": "decrease",
            "quantity": "1.250",
            "reason": "Physical count found missing stock",
            "idempotency_key": str(uuid4()),
        }
    )
    decreased = client.post("/api/v1/inventory/adjustments/", payload, format="json")
    assert decreased.status_code == 201, decreased.data
    assert decreased.data["signed_quantity"] == "-1.250"
    balance = InventoryBalance.objects.get(item_id=item["id"], warehouse_id=warehouse["id"])
    assert balance.current_quantity == Decimal("6.250")
    assert balance.source_movement_version == 3


@pytest.mark.django_db
def test_stock_adjustment_cannot_make_balance_negative() -> None:
    _, client = _admin()
    _, warehouse, item = _catalog(client, opening="2.000")
    before = InventoryMovement.objects.count()
    response = client.post(
        "/api/v1/inventory/adjustments/",
        {
            "item_id": item["id"],
            "warehouse_id": warehouse["id"],
            "direction": "decrease",
            "quantity": "2.001",
            "movement_date": date.today().isoformat(),
            "reason": "Correct stock count",
            "idempotency_key": str(uuid4()),
        },
        format="json",
    )
    assert response.status_code == 409
    assert InventoryMovement.objects.count() == before
    assert InventoryBalance.objects.get(item_id=item["id"]).current_quantity == Decimal("2.000")


@pytest.mark.django_db
def test_stock_adjustment_requires_its_dedicated_permission() -> None:
    _, admin_client = _admin()
    _, warehouse, item = _catalog(admin_client, opening="3.000")
    no_permission = _limited_client("inventory.stock.view")
    payload = {
        "item_id": item["id"],
        "warehouse_id": warehouse["id"],
        "direction": "increase",
        "quantity": "1.000",
        "movement_date": date.today().isoformat(),
        "reason": "Verified stock count",
        "idempotency_key": str(uuid4()),
    }
    assert (
        no_permission.post("/api/v1/inventory/adjustments/", payload, format="json").status_code
        == 403
    )
    allowed = _limited_client("inventory.stock.adjust")
    response = allowed.post("/api/v1/inventory/adjustments/", payload, format="json")
    assert response.status_code == 201, response.data


@pytest.mark.django_db
def test_negative_stock_is_rejected_without_writing_a_movement() -> None:
    _, client = _admin()
    _, warehouse, item = _catalog(client, opening="2.000")
    before = InventoryMovement.objects.count()
    response = client.post(
        "/api/v1/inventory/movements/",
        {
            "item_id": item["id"],
            "warehouse_id": warehouse["id"],
            "kind": "outbound",
            "quantity": "2.001",
            "movement_date": date.today().isoformat(),
            "reason": "Overdraw attempt",
            "idempotency_key": str(uuid4()),
        },
        format="json",
    )
    assert response.status_code == 409
    assert InventoryMovement.objects.count() == before
    assert InventoryBalance.objects.get(item_id=item["id"]).current_quantity == Decimal("2.000")


@pytest.mark.django_db
def test_idempotency_key_cannot_be_reused_for_a_different_payload() -> None:
    _, client = _admin()
    _, warehouse, item = _catalog(client, opening="5.000")
    key = str(uuid4())
    payload = {
        "item_id": item["id"],
        "warehouse_id": warehouse["id"],
        "kind": "inbound",
        "quantity": "1.000",
        "movement_date": date.today().isoformat(),
        "reason": "Delivery",
        "idempotency_key": key,
    }
    assert client.post("/api/v1/inventory/movements/", payload, format="json").status_code == 201
    payload["quantity"] = "2.000"
    response = client.post("/api/v1/inventory/movements/", payload, format="json")
    assert response.status_code == 409


@pytest.mark.django_db
def test_low_stock_filter_and_deactivation_guard() -> None:
    _, client = _admin()
    _, warehouse, item = _catalog(client, opening="2.000")
    low = client.get("/api/v1/inventory/balances/?low_stock_only=true")
    assert low.status_code == 200
    assert len(low.data["results"]) == 1
    assert low.data["results"][0]["below_reorder_threshold"] is True

    low_distinct = client.get("/api/v1/inventory/balances/?stock_state=low")
    assert low_distinct.status_code == 200
    assert low_distinct.data["count"] == 1
    assert client.get("/api/v1/inventory/balances/?stock_state=depleted").data["count"] == 0
    assert client.get("/api/v1/inventory/balances/?stock_state=invalid").status_code == 400

    blocked = client.post(f"/api/v1/inventory/items/{item['id']}/", {}, format="json")
    assert blocked.status_code == 409

    movement = client.post(
        "/api/v1/inventory/movements/",
        {
            "item_id": item["id"],
            "warehouse_id": warehouse["id"],
            "kind": "outbound",
            "quantity": "2.000",
            "movement_date": date.today().isoformat(),
            "reason": "Clear remaining stock",
            "idempotency_key": str(uuid4()),
        },
        format="json",
    )
    assert movement.status_code == 201
    assert client.get("/api/v1/inventory/balances/?stock_state=low").data["count"] == 0
    depleted = client.get("/api/v1/inventory/balances/?stock_state=depleted")
    assert depleted.status_code == 200
    assert depleted.data["count"] == 1
    assert depleted.data["results"][0]["item"] == item["id"]
    deactivated = client.post(f"/api/v1/inventory/items/{item['id']}/", {}, format="json")
    assert deactivated.status_code == 200
    assert deactivated.data["is_active"] is False


@pytest.mark.django_db
def test_movement_rows_are_append_only_at_model_and_database_level() -> None:
    actor, client = _admin()
    _, warehouse, item = _catalog(client, opening="1.000")
    movement = InventoryMovement.objects.get(item_id=item["id"])
    movement.reason = "tampered"
    with pytest.raises(ValueError, match="append-only"):
        movement.save()

    if connection.vendor == "postgresql":
        with pytest.raises(DatabaseError):
            with transaction.atomic():
                InventoryMovement.objects.filter(pk=movement.pk).update(reason="tampered")
    assert InventoryMovement.objects.get(pk=movement.pk).reason == "Initial verified stock"
    balance = InventoryBalance.objects.get(item_id=item["id"])
    if connection.vendor == "postgresql":
        with pytest.raises(DatabaseError):
            with transaction.atomic():
                InventoryBalance.objects.filter(pk=balance.pk).update(
                    current_quantity=Decimal("99.000")
                )
    balance.refresh_from_db()
    assert balance.current_quantity == Decimal("1.000")
    assert actor.pk == movement.actor_id


def _completed_treatment(actor: Any) -> TreatmentItem:
    count = Patient.objects.count() + 1
    patient = Patient.objects.create(
        file_number=f"{count:08d}",
        alternate_identifier=f"INV-{count}",
        first_name="Inventory",
        last_name=f"Patient {count}",
        created_by=actor,
        updated_by=actor,
    )
    session = TreatmentSession.objects.create(
        session_number=f"INV-{uuid4().hex[:8].upper()}",
        patient_id=patient.pk,
        session_date=date.today(),
        status=TreatmentSession.Status.COMPLETED,
        created_by=actor,
        updated_by=actor,
    )
    return TreatmentItem.objects.create(
        session=session,
        treatment_name_snapshot="Completed treatment",
        treatment_price_snapshot=Decimal("1000.00"),
        doctor_id=uuid4(),
        patient_share=Decimal("1000.00"),
        status=TreatmentItem.Status.COMPLETED,
        created_by=actor,
        updated_by=actor,
    )


@pytest.mark.django_db
def test_completed_treatment_consumption_links_the_stock_ledger() -> None:
    actor, client = _admin()
    _, warehouse, item = _catalog(client, opening="8.000")
    treatment = _completed_treatment(actor)
    response = client.post(
        "/api/v1/inventory/treatment-consumptions/",
        {
            "treatment_item_id": str(treatment.pk),
            "item_id": item["id"],
            "warehouse_id": warehouse["id"],
            "quantity": "1.250",
            "movement_date": date.today().isoformat(),
            "reason": "Material used during treatment",
            "idempotency_key": str(uuid4()),
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    movement = InventoryMovement.objects.get(pk=response.data["id"])
    assert movement.kind == InventoryMovement.Kind.CONSUMPTION
    assert movement.treatment_item_id == treatment.pk
    assert movement.signed_quantity == Decimal("-1.250")
    assert InventoryBalance.objects.get(item_id=item["id"]).current_quantity == Decimal("6.750")


@pytest.mark.django_db
def test_treatment_consumption_requires_completed_treatment() -> None:
    actor, client = _admin()
    _, warehouse, item = _catalog(client, opening="4.000")
    treatment = _completed_treatment(actor)
    treatment.status = TreatmentItem.Status.IN_PROGRESS
    treatment.save(update_fields=["status"])
    response = client.post(
        "/api/v1/inventory/treatment-consumptions/",
        {
            "treatment_item_id": str(treatment.pk),
            "item_id": item["id"],
            "warehouse_id": warehouse["id"],
            "quantity": "1.000",
            "movement_date": date.today().isoformat(),
            "reason": "Material usage",
            "idempotency_key": str(uuid4()),
        },
        format="json",
    )
    assert response.status_code == 409
    assert InventoryMovement.objects.filter(kind=InventoryMovement.Kind.CONSUMPTION).count() == 0


@pytest.mark.django_db(transaction=True)
def test_concurrent_outbound_movements_cannot_overdraw_one_warehouse() -> None:
    actor, client = _admin()
    _, warehouse, item = _catalog(client, opening="10.000")
    barrier = Barrier(2)

    def issue() -> str:
        close_old_connections()
        from dr_saadat.apps.inventory.application.commands import (
            InventoryStateConflict,
            record_stock_movement,
        )

        barrier.wait()
        try:
            record_stock_movement(
                item_id=int(item["id"]),
                warehouse_id=int(warehouse["id"]),
                kind=InventoryMovement.Kind.OUTBOUND,
                quantity=Decimal("7.000"),
                movement_date=date.today(),
                reason="Concurrent stock issue",
                idempotency_key=uuid4(),
                actor=User.objects.get(pk=actor.pk),
            )
            result = "success"
        except InventoryStateConflict:
            result = "rejected"
        finally:
            close_old_connections()
        return result

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: issue(), range(2)))
    assert sorted(results) == ["rejected", "success"]
    balance = InventoryBalance.objects.get(item_id=item["id"], warehouse_id=warehouse["id"])
    assert balance.current_quantity == Decimal("3.000")


@pytest.mark.django_db
def test_inventory_transfer_rolls_back_parent_and_first_movement_when_second_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    actor, client = _admin()
    _, source, item = _catalog(client, opening="10.000")
    destination_response = client.post(
        "/api/v1/inventory/warehouses/",
        {"code": "transfer-rollback-destination", "name": "Transfer rollback destination"},
        format="json",
    )
    assert destination_response.status_code == 201, destination_response.data
    destination_id = destination_response.data["id"]
    source_balance = InventoryBalance.objects.get(
        item_id=item["id"],
        warehouse_id=source["id"],
    )
    initial_movement_ids = set(
        InventoryMovement.objects.filter(item_id=item["id"]).values_list("pk", flat=True)
    )
    initial_transfer_count = InventoryTransfer.objects.count()
    initial_audit_count = AuditEvent.objects.filter(
        module="inventory",
        action="inventory.stock.transferred",
    ).count()
    idempotency_key = uuid4()

    movement_manager = InventoryMovement.objects
    original_create = movement_manager.create
    calls = 0

    def fail_second_movement(*args: object, **kwargs: object) -> InventoryMovement:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("injected failure while writing transfer-in movement")
        return original_create(*args, **kwargs)

    monkeypatch.setattr(movement_manager, "create", fail_second_movement)

    with pytest.raises(RuntimeError, match="injected failure"):
        transfer_stock_between_warehouses(
            item_id=int(item["id"]),
            from_warehouse_id=int(source["id"]),
            to_warehouse_id=int(destination_id),
            quantity=Decimal("4.000"),
            transfer_date=date.today(),
            reason="Rollback transfer after injected second-leg failure",
            idempotency_key=idempotency_key,
            actor=actor,
        )

    source_balance.refresh_from_db()
    assert calls == 2
    assert source_balance.current_quantity == Decimal("10.000")
    assert not InventoryBalance.objects.filter(
        item_id=item["id"],
        warehouse_id=destination_id,
    ).exists()
    assert InventoryTransfer.objects.count() == initial_transfer_count
    assert (
        set(InventoryMovement.objects.filter(item_id=item["id"]).values_list("pk", flat=True))
        == initial_movement_ids
    )
    assert not InventoryTransfer.objects.filter(idempotency_key=idempotency_key).exists()
    assert (
        AuditEvent.objects.filter(
            module="inventory",
            action="inventory.stock.transferred",
        ).count()
        == initial_audit_count
    )


def _limited_client(*permissions: str) -> APIClient:
    count = User.objects.count() + 1
    user = User.objects.create_user(
        username=f"inventory-limited-{count}",
        password="Strong-test-password-123",
    )
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(code=f"inventory_role_{count}", name="Inventory limited role")
    role.permissions.set(PermissionCode.objects.filter(code__in=permissions))
    profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.mark.django_db
def test_unit_precision_is_enforced_for_opening_stock() -> None:
    _, client = _admin()
    _, warehouse, _ = _catalog(client)
    unit = client.post(
        "/api/v1/inventory/units/",
        {"code": "pcs", "name": "Piece", "decimal_places": 0},
        format="json",
    )
    assert unit.status_code == 201, unit.data
    response = client.post(
        "/api/v1/inventory/items/",
        {
            "code": "FRACTIONAL-PCS",
            "name": "Fractional piece item",
            "category_code": "materials",
            "unit_id": unit.data["id"],
            "opening_warehouse_id": warehouse["id"],
            "opening_quantity": "1.500",
            "opening_date": date.today().isoformat(),
            "opening_reason": "Initial stock",
            "opening_idempotency_key": str(uuid4()),
        },
        format="json",
    )
    assert response.status_code == 400
    assert not InventoryItem.objects.filter(code="FRACTIONAL-PCS").exists()


@pytest.mark.django_db
def test_inventory_permissions_are_separated_by_operation() -> None:
    _, admin_client = _admin()
    _catalog(admin_client)
    catalogue_reader = _limited_client("inventory.catalog.view")

    assert catalogue_reader.get("/api/v1/inventory/items/").status_code == 200
    assert catalogue_reader.get("/api/v1/inventory/balances/").status_code == 403
    assert (
        catalogue_reader.post(
            "/api/v1/inventory/units/",
            {"code": "box", "name": "Box", "decimal_places": 0},
            format="json",
        ).status_code
        == 403
    )
    treatment_limited = _limited_client("inventory.stock.consume_for_treatment")
    assert (
        treatment_limited.post(
            "/api/v1/inventory/treatment-consumptions/", {}, format="json"
        ).status_code
        == 403
    )


@pytest.mark.django_db
def test_warehouse_transfer_posts_paired_movements_atomically_and_idempotently() -> None:
    _, client = _admin()
    _, source, item = _catalog(client, opening="10.000")
    destination_response = client.post(
        "/api/v1/inventory/warehouses/",
        {"code": "secondary", "name": "Secondary warehouse"},
        format="json",
    )
    assert destination_response.status_code == 201, destination_response.data
    destination = destination_response.data
    key = str(uuid4())
    payload = {
        "item_id": item["id"],
        "from_warehouse_id": source["id"],
        "to_warehouse_id": destination["id"],
        "quantity": "4.000",
        "transfer_date": date.today().isoformat(),
        "reason": "Move stock to secondary location",
        "idempotency_key": key,
    }
    first = client.post("/api/v1/inventory/transfers/", payload, format="json")
    replay = client.post("/api/v1/inventory/transfers/", payload, format="json")
    assert first.status_code == 201, first.data
    assert replay.status_code == 201, replay.data
    assert len(first.data) == 2
    assert len(replay.data) == 2
    assert {row["kind"] for row in first.data} == {"transfer_in", "transfer_out"}
    assert len(InventoryTransfer.objects.filter(idempotency_key=key)) == 1
    assert InventoryBalance.objects.get(
        item_id=item["id"], warehouse_id=source["id"]
    ).current_quantity == Decimal("6.000")
    assert InventoryBalance.objects.get(
        item_id=item["id"], warehouse_id=destination["id"]
    ).current_quantity == Decimal("4.000")
    assert InventoryMovement.objects.filter(transfer__id=first.data[0]["transfer_id"]).count() == 2


@pytest.mark.django_db
def test_warehouse_transfer_rejects_insufficient_source_stock() -> None:
    _, client = _admin()
    _, source, item = _catalog(client, opening="1.000")
    destination = client.post(
        "/api/v1/inventory/warehouses/",
        {"code": "secondary", "name": "Secondary warehouse"},
        format="json",
    ).data
    response = client.post(
        "/api/v1/inventory/transfers/",
        {
            "item_id": item["id"],
            "from_warehouse_id": source["id"],
            "to_warehouse_id": destination["id"],
            "quantity": "2.000",
            "transfer_date": date.today().isoformat(),
            "reason": "Attempt to over-transfer",
            "idempotency_key": str(uuid4()),
        },
        format="json",
    )
    assert response.status_code == 409
    assert InventoryTransfer.objects.count() == 0
    assert InventoryMovement.objects.filter(kind__startswith="transfer_").count() == 0


@pytest.mark.django_db
def test_inventory_unit_cannot_change_after_ledger_activity() -> None:
    _, client = _admin()
    unit, _, item = _catalog(client, opening="2.000")
    alternate_unit = client.post(
        "/api/v1/inventory/units/",
        {"code": "gram", "name": "Gram", "decimal_places": 3},
        format="json",
    )
    assert alternate_unit.status_code == 201
    response = client.patch(
        f"/api/v1/inventory/items/{item['id']}/",
        {"unit_id": alternate_unit.data["id"]},
        format="json",
    )
    assert response.status_code == 409
    unchanged = InventoryItem.objects.get(pk=item["id"])
    assert unchanged.unit_id == int(unit["id"])


@pytest.mark.django_db
def test_inventory_serializers_reject_overposted_fields() -> None:
    _, client = _admin()
    response = client.post(
        "/api/v1/inventory/units/",
        {
            "code": "piece",
            "name": "Piece",
            "decimal_places": 0,
            "is_active": False,
        },
        format="json",
    )
    assert response.status_code == 400
    assert not InventoryUnit.objects.filter(code="piece").exists()


@pytest.mark.django_db(transaction=True)
def test_concurrent_transfers_cannot_overdraw_one_source_balance() -> None:
    actor, client = _admin()
    _, source, item = _catalog(client, opening="10.000")
    destinations = []
    for code in ("transfer-race-a", "transfer-race-b"):
        response = client.post(
            "/api/v1/inventory/warehouses/",
            {"code": code, "name": f"Transfer race {code}"},
            format="json",
        )
        assert response.status_code == 201, response.data
        destinations.append(response.data)

    barrier = Barrier(2)

    def transfer(destination: dict) -> int:
        close_old_connections()
        worker = APIClient()
        worker.force_authenticate(user=User.objects.get(pk=actor.pk))
        barrier.wait()
        try:
            response = worker.post(
                "/api/v1/inventory/transfers/",
                {
                    "item_id": item["id"],
                    "from_warehouse_id": source["id"],
                    "to_warehouse_id": destination["id"],
                    "quantity": "7.000",
                    "transfer_date": date.today().isoformat(),
                    "reason": "Concurrent source-balance protection",
                    "idempotency_key": str(uuid4()),
                },
                format="json",
            )
            return response.status_code
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(transfer, destinations))

    assert sorted(statuses) == [201, 409]
    source_balance = InventoryBalance.objects.get(item_id=item["id"], warehouse_id=source["id"])
    assert source_balance.current_quantity == Decimal("3.000")
    assert InventoryTransfer.objects.count() == 1
    assert InventoryMovement.objects.filter(kind__startswith="transfer_").count() == 2


@pytest.mark.django_db
def test_reception_cannot_consume_or_list_hidden_treatment_movements() -> None:
    actor, admin = _admin()
    _, warehouse, item = _catalog(admin, opening="4.000")
    treatment = _completed_treatment(actor)
    treatment.hidden_from_reception = True
    treatment.save(update_fields=["hidden_from_reception"])
    payload = {
        "treatment_item_id": str(treatment.pk),
        "item_id": item["id"],
        "warehouse_id": warehouse["id"],
        "quantity": "1.000",
        "movement_date": date.today().isoformat(),
        "reason": "Material usage",
        "idempotency_key": str(uuid4()),
    }
    created = admin.post("/api/v1/inventory/treatment-consumptions/", payload, format="json")
    assert created.status_code == 201, created.data
    reception = User.objects.create_user(username="inventory-hidden-reception")
    profile = IdentityProfile.objects.create(user=reception)
    role, _ = Role.objects.get_or_create(code="receptionist", defaults={"name": "Receptionist"})
    role.permissions.add(
        *PermissionCode.objects.filter(
            code__in=(
                "patients.read",
                "treatments.read",
                "inventory.stock.consume_for_treatment",
                "inventory.stock.view",
            )
        )
    )
    profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=reception)
    payload["idempotency_key"] = str(uuid4())
    assert (
        client.post("/api/v1/inventory/treatment-consumptions/", payload, format="json").status_code
        == 404
    )
    listed = client.get("/api/v1/inventory/movements/")
    assert listed.status_code == 200, listed.data
    assert listed.data["count"] == 1
    assert all(row["treatment_item_id"] != str(treatment.pk) for row in listed.data["results"])
    assert InventoryBalance.objects.get(
        item_id=item["id"], warehouse_id=warehouse["id"]
    ).current_quantity == Decimal("3.000")
