"""Workday lifecycle, immutable snapshots and closed-day write guards."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from decimal import Decimal
from threading import Barrier
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.db import close_old_connections
from django.utils import timezone
from rest_framework.test import APIClient

from dr_saadat.apps.clinic.models import ClinicProfile, Installation
from dr_saadat.apps.finance.extra_models import CashboxMovement, PatientPaymentTender
from dr_saadat.apps.finance.models import PatientAccount, PatientLedgerEntry
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.inventory.models import InventoryMovement
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.treatments.models import TreatmentItem, TreatmentSession
from dr_saadat.apps.workdays.application.commands import (
    WorkdayStateConflict,
    assert_workday_open,
    capture_treatment_financial_snapshot,
    capture_workday_totals,
    close_workday,
    get_or_create_workday,
)
from dr_saadat.apps.workdays.models import (
    TreatmentFinancialSnapshot,
    Workday,
    WorkdayCloseSnapshot,
    WorkdayEvent,
)

User = get_user_model()


def _admin() -> tuple[Any, APIClient]:
    count = User.objects.count() + 1
    user = User.objects.create_superuser(
        username=f"workday-admin-{count}",
        email=f"workday-admin-{count}@example.test",
        password="Strong-test-password-123",
    )
    IdentityProfile.objects.create(user=user)
    client = APIClient()
    client.force_authenticate(user=user)
    return user, client


def _operator_with_permissions(*codes: str) -> tuple[Any, APIClient]:
    count = User.objects.count() + 1
    user = User.objects.create_user(
        username=f"workday-operator-{count}",
        password="Strong-test-password-123",
    )
    profile = IdentityProfile.objects.create(user=user)
    permission_rows = [
        PermissionCode.objects.get_or_create(
            code=code, defaults={"description": f"Test permission {code}"}
        )[0]
        for code in codes
    ]
    role = Role.objects.create(code=f"workday_operator_{count}", name="Workday operator")
    role.permissions.set(permission_rows)
    profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    return user, client


def _completed_treatment(actor: Any, *, service_date: date) -> TreatmentItem:
    session = TreatmentSession.objects.create(
        session_number=f"WD{TreatmentSession.objects.count() + 1:010d}",
        patient_id=uuid4(),
        session_date=service_date,
        created_by=actor,
        updated_by=actor,
    )
    return TreatmentItem.objects.create(
        session=session,
        treatment_name_snapshot="Composite restoration",
        treatment_code_snapshot="REST-01",
        treatment_price_snapshot=Decimal("1500000.00"),
        doctor_id=uuid4(),
        patient_share=Decimal("1200000.00"),
        insurance_share=Decimal("300000.00"),
        status=TreatmentItem.Status.COMPLETED,
        created_by=actor,
        updated_by=actor,
    )


@pytest.mark.django_db
def test_current_workday_is_created_with_system_event_and_timezone_date() -> None:
    _, client = _admin()
    response = client.get("/api/v1/workdays/current/")

    assert response.status_code == 200
    assert response.data["business_date"] == timezone.localdate()
    workday = Workday.objects.get(business_date=timezone.localdate())
    event = WorkdayEvent.objects.get(workday=workday)
    assert event.event_kind == WorkdayEvent.Kind.SYSTEM_OPENED
    assert event.actor is None
    assert event.actor_label_snapshot == "سیستم"
    assert workday.opened_by is None


@pytest.mark.django_db
def test_close_captures_versioned_hash_and_append_only_event() -> None:
    actor, client = _admin()
    response = client.post("/api/v1/workdays/close/", {}, format="json")

    assert response.status_code == 200, response.data
    workday = Workday.objects.get(business_date=timezone.localdate())
    snapshot = WorkdayCloseSnapshot.objects.get(workday=workday, version=1)
    assert workday.state == Workday.State.CLOSED
    assert response.data["snapshot"]["sha256"] == snapshot.totals_sha256
    assert len(snapshot.totals_sha256) == 64
    assert WorkdayEvent.objects.filter(
        workday=workday, event_kind=WorkdayEvent.Kind.CLOSED, actor=actor, snapshot_version=1
    ).exists()
    with pytest.raises(ValueError, match="immutable"):
        snapshot.delete()


@pytest.mark.django_db
def test_close_is_blocked_when_completed_treatment_has_no_financial_snapshot() -> None:
    actor, client = _admin()
    service_date = timezone.localdate()
    _completed_treatment(actor, service_date=service_date)

    response = client.post("/api/v1/workdays/close/", {}, format="json")

    assert response.status_code == 409
    assert response.data["error"]["code"] == "CONFLICT"
    assert Workday.objects.get(business_date=service_date).state == Workday.State.OPEN
    assert WorkdayCloseSnapshot.objects.count() == 0


@pytest.mark.django_db
def test_completed_treatment_snapshot_balances_and_is_immutable() -> None:
    actor, _ = _admin()
    item = _completed_treatment(actor, service_date=timezone.localdate())

    snapshot = capture_treatment_financial_snapshot(treatment_item=item, actor=actor)

    assert snapshot.gross_amount == Decimal("1500000.00")
    assert snapshot.patient_share == Decimal("1200000.00")
    assert snapshot.insurer_share == Decimal("300000.00")
    assert TreatmentFinancialSnapshot.objects.filter(treatment_item=item).count() == 1
    with pytest.raises(ValueError, match="immutable"):
        snapshot.delete()


@pytest.mark.django_db
def test_reopen_requires_manager_reason_and_preserves_previous_snapshot() -> None:
    actor, client = _admin()
    close_response = client.post("/api/v1/workdays/close/", {}, format="json")
    assert close_response.status_code == 200, close_response.data

    invalid = client.post(
        "/api/v1/workdays/reopen/",
        {"business_date": timezone.localdate().isoformat(), "reason": "x"},
        format="json",
    )
    assert invalid.status_code == 400

    reopened = client.post(
        "/api/v1/workdays/reopen/",
        {
            "business_date": timezone.localdate().isoformat(),
            "reason": "Correct a missed cash receipt",
        },
        format="json",
    )
    assert reopened.status_code == 200, reopened.data
    workday = Workday.objects.get(business_date=timezone.localdate())
    assert workday.state == Workday.State.OPEN
    assert workday.reopened_by == actor
    assert workday.reopen_reason == "Correct a missed cash receipt"
    assert WorkdayCloseSnapshot.objects.filter(workday=workday, version=1).exists()
    assert WorkdayEvent.objects.filter(
        workday=workday, event_kind=WorkdayEvent.Kind.REOPENED, snapshot_version=1
    ).exists()

    closed_again = client.post("/api/v1/workdays/close/", {}, format="json")
    assert closed_again.status_code == 200, closed_again.data
    assert WorkdayCloseSnapshot.objects.filter(workday=workday, version=2).exists()
    assert WorkdayEvent.objects.filter(
        workday=workday, event_kind=WorkdayEvent.Kind.CLOSED, snapshot_version=2
    ).exists()


@pytest.mark.django_db
def test_closed_workday_rejects_business_mutation_until_reopened() -> None:
    actor, client = _admin()
    response = client.post("/api/v1/workdays/close/", {}, format="json")
    assert response.status_code == 200, response.data

    with pytest.raises(WorkdayStateConflict, match="closed"):
        assert_workday_open(timezone.localdate())

    reopened = client.post(
        "/api/v1/workdays/reopen/",
        {"business_date": timezone.localdate().isoformat(), "reason": "Verified correction"},
        format="json",
    )
    assert reopened.status_code == 200
    assert assert_workday_open(timezone.localdate()) is not None


@pytest.mark.django_db
def test_workday_close_requires_manager_role_even_with_permission_code() -> None:
    _, client = _operator_with_permissions("workday.close")
    response = client.post("/api/v1/workdays/close/", {}, format="json")

    assert response.status_code == 403
    assert not Workday.objects.filter(business_date=timezone.localdate()).exists()


@pytest.mark.django_db
def test_reopening_unknown_workday_returns_not_found() -> None:
    _, client = _admin()
    response = client.post(
        "/api/v1/workdays/reopen/",
        {"business_date": "2020-01-01", "reason": "Restore a historical entry"},
        format="json",
    )
    assert response.status_code == 404


@pytest.mark.django_db
def test_inventory_posting_is_rejected_after_workday_close() -> None:
    _, client = _admin()
    unit = client.post(
        "/api/v1/inventory/units/",
        {"code": "wd-g", "name": "Gram", "decimal_places": 3},
        format="json",
    )
    assert unit.status_code == 201, unit.data
    warehouse = client.post(
        "/api/v1/inventory/warehouses/",
        {"code": "wd-main", "name": "Workday test warehouse"},
        format="json",
    )
    assert warehouse.status_code == 201, warehouse.data
    item = client.post(
        "/api/v1/inventory/items/",
        {
            "code": "WD-ITEM-01",
            "name": "Workday test material",
            "category_code": "materials",
            "unit_id": unit.data["id"],
            "reorder_threshold": "1.000",
            "opening_quantity": "5.000",
            "opening_warehouse_id": warehouse.data["id"],
            "opening_date": timezone.localdate().isoformat(),
            "opening_reason": "Initial verified stock",
            "opening_idempotency_key": str(uuid4()),
        },
        format="json",
    )
    assert item.status_code == 201, item.data
    movement_count = InventoryMovement.objects.count()

    closed = client.post("/api/v1/workdays/close/", {}, format="json")
    assert closed.status_code == 200, closed.data

    blocked = client.post(
        "/api/v1/inventory/movements/",
        {
            "item_id": item.data["id"],
            "warehouse_id": warehouse.data["id"],
            "kind": "inbound",
            "quantity": "1.000",
            "movement_date": timezone.localdate().isoformat(),
            "reason": "Supplier delivery after close",
            "idempotency_key": str(uuid4()),
        },
        format="json",
    )

    assert blocked.status_code == 409, blocked.data
    assert InventoryMovement.objects.count() == movement_count


@pytest.mark.django_db
def test_active_manager_with_close_permission_can_close_workday() -> None:
    count = User.objects.count() + 1
    user = User.objects.create_user(
        username=f"workday-real-manager-{count}",
        password="Strong-test-password-123",
    )
    profile = IdentityProfile.objects.create(user=user)
    permission = PermissionCode.objects.get(code="workday.close")
    manager_role, _ = Role.objects.get_or_create(
        code="manager",
        defaults={"name": "Manager"},
    )
    manager_role.permissions.add(permission)
    profile.roles.add(manager_role)
    client = APIClient()
    client.force_authenticate(user=user)

    response = client.post("/api/v1/workdays/close/", {}, format="json")

    assert response.status_code == 200, response.data
    assert Workday.objects.get(business_date=timezone.localdate()).closed_by == user


@pytest.mark.django_db(transaction=True)
def test_workday_close_serializes_against_concurrent_inventory_posting() -> None:
    actor, client = _admin()
    unit = client.post(
        "/api/v1/inventory/units/",
        {"code": "wd-race-g", "name": "Race gram", "decimal_places": 3},
        format="json",
    )
    assert unit.status_code == 201, unit.data
    warehouse = client.post(
        "/api/v1/inventory/warehouses/",
        {"code": "wd-race-main", "name": "Workday race warehouse"},
        format="json",
    )
    assert warehouse.status_code == 201, warehouse.data
    item = client.post(
        "/api/v1/inventory/items/",
        {
            "code": "WD-RACE-ITEM",
            "name": "Workday race material",
            "category_code": "materials",
            "unit_id": unit.data["id"],
            "reorder_threshold": "1.000",
            "opening_quantity": "5.000",
            "opening_warehouse_id": warehouse.data["id"],
            "opening_date": timezone.localdate().isoformat(),
            "opening_reason": "Initial verified stock",
            "opening_idempotency_key": str(uuid4()),
        },
        format="json",
    )
    assert item.status_code == 201, item.data
    barrier = Barrier(2)

    def close_day() -> int:
        close_old_connections()
        worker = APIClient()
        worker.force_authenticate(user=User.objects.get(pk=actor.pk))
        barrier.wait(timeout=10)
        try:
            return worker.post("/api/v1/workdays/close/", {}, format="json").status_code
        finally:
            close_old_connections()

    def post_inventory() -> int:
        close_old_connections()
        worker = APIClient()
        worker.force_authenticate(user=User.objects.get(pk=actor.pk))
        barrier.wait(timeout=10)
        try:
            response = worker.post(
                "/api/v1/inventory/movements/",
                {
                    "item_id": item.data["id"],
                    "warehouse_id": warehouse.data["id"],
                    "kind": "outbound",
                    "quantity": "1.000",
                    "movement_date": timezone.localdate().isoformat(),
                    "reason": "Concurrent close serialization check",
                    "idempotency_key": str(uuid4()),
                },
                format="json",
            )
            return response.status_code
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as executor:
        close_future = executor.submit(close_day)
        movement_future = executor.submit(post_inventory)
        close_status = close_future.result()
        movement_status = movement_future.result()

    assert close_status == 200
    assert movement_status in {201, 409}
    snapshot = WorkdayCloseSnapshot.objects.get(
        workday__business_date=timezone.localdate(), version=1
    )
    assert snapshot.totals["inventory_movement_count"] == InventoryMovement.objects.count()
    if movement_status == 201:
        assert snapshot.totals["inventory_movement_count"] == 2
    else:
        assert snapshot.totals["inventory_movement_count"] == 1


@pytest.mark.django_db
def test_workday_close_rolls_back_state_and_snapshot_when_final_event_write_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    actor, _ = _admin()
    business_date = timezone.localdate()
    workday = get_or_create_workday(business_date=business_date)
    original_event_ids = set(workday.events.values_list("pk", flat=True))
    assert workday.state == Workday.State.OPEN
    assert WorkdayCloseSnapshot.objects.filter(workday=workday).count() == 0

    def fail_final_event(**kwargs: object) -> WorkdayEvent:
        raise RuntimeError("injected failure while writing workday close event")

    monkeypatch.setattr(
        "dr_saadat.apps.workdays.application.commands._append_event",
        fail_final_event,
    )

    with pytest.raises(RuntimeError, match="injected failure"):
        close_workday(actor=actor, business_date=business_date)

    workday.refresh_from_db()
    assert workday.state == Workday.State.OPEN
    assert workday.closed_at is None
    assert workday.closed_by_id is None
    assert WorkdayCloseSnapshot.objects.filter(workday=workday).count() == 0
    assert set(workday.events.values_list("pk", flat=True)) == original_event_ids
    assert workday.events.filter(event_kind=WorkdayEvent.Kind.CLOSED).count() == 0


@pytest.mark.django_db
def test_close_reconciles_physical_cash_and_records_balanced_count() -> None:
    actor, client = _admin()
    response = client.post(
        "/api/v1/workdays/close/",
        {"cash_counted_rial": 0},
        format="json",
    )
    assert response.status_code == 200, response.data
    snapshot = WorkdayCloseSnapshot.objects.get(
        workday__business_date=timezone.localdate(), version=1
    )
    assert snapshot.totals["cashbox_counted_rial"] == 0
    assert snapshot.totals["cashbox_variance_rial"] == 0
    assert snapshot.totals["cashbox_reconciliation_status"] == "balanced"
    assert snapshot.totals["cashbox_variance_reason"] == ""


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("counted", "reason", "expected_status", "expected_variance"),
    [
        (900, "Physical shortage verified", "short", -100),
        (1_100, "Unrecorded cash found", "over", 100),
    ],
)
def test_close_records_cash_variance_and_requires_reason(
    counted: int, reason: str, expected_status: str, expected_variance: int
) -> None:
    _, client = _admin()
    opening_balance = client.post(
        "/api/v1/finance/cashbox/adjustments/",
        {
            "direction": "in",
            "amount_rial": 1_000,
            "reason": "Synthetic opening float",
            "source_key": "test:workday:opening-float",
            "opening_balance": True,
        },
        format="json",
    )
    assert opening_balance.status_code == 201, opening_balance.data
    invalid = client.post("/api/v1/workdays/close/", {"cash_counted_rial": counted}, format="json")
    assert invalid.status_code == 400
    assert WorkdayCloseSnapshot.objects.count() == 0
    assert Workday.objects.get(business_date=timezone.localdate()).state == Workday.State.OPEN

    response = client.post(
        "/api/v1/workdays/close/",
        {"cash_counted_rial": counted, "cash_variance_reason": reason},
        format="json",
    )
    assert response.status_code == 200, response.data
    snapshot = WorkdayCloseSnapshot.objects.get(
        workday__business_date=timezone.localdate(), version=1
    )
    assert snapshot.totals["cashbox_counted_rial"] == counted
    assert snapshot.totals["cashbox_variance_rial"] == expected_variance
    assert snapshot.totals["cashbox_reconciliation_status"] == expected_status
    assert snapshot.totals["cashbox_variance_reason"] == reason


@pytest.mark.django_db
def test_close_rejects_cash_variance_reason_without_count_and_invalid_count() -> None:
    _, client = _admin()
    no_count = client.post(
        "/api/v1/workdays/close/",
        {"cash_variance_reason": "Cash is missing"},
        format="json",
    )
    assert no_count.status_code == 400
    invalid_count = client.post(
        "/api/v1/workdays/close/",
        {"cash_counted_rial": -1},
        format="json",
    )
    assert invalid_count.status_code == 400
    assert not WorkdayCloseSnapshot.objects.exists()


@pytest.mark.django_db
def test_workday_financial_totals_use_clinic_date_across_utc_midnight() -> None:
    actor, _ = _admin()
    installation = Installation.objects.create()
    ClinicProfile.objects.create(
        installation=installation,
        name="Timezone finance test clinic",
        timezone="Europe/Berlin",
    )
    patient_count = Patient.objects.count() + 1
    patient = Patient.objects.create(
        file_number=f"{patient_count:08d}",
        alternate_identifier=f"WD-TZ-{patient_count}",
        first_name="Timezone",
        last_name="Finance",
        created_by=actor,
        updated_by=actor,
    )
    account = PatientAccount.objects.create(patient=patient)
    with patch(
        "django.utils.timezone.now",
        return_value=datetime(2026, 12, 5, 23, 30, tzinfo=UTC),
    ):
        ledger_entry = PatientLedgerEntry.objects.create(
            account=account,
            entry_type=PatientLedgerEntry.EntryType.RECEIPT,
            amount_rial=1_000,
            balance_delta_rial=-1_000,
            created_by=actor,
        )
        PatientPaymentTender.objects.create(
            ledger_entry=ledger_entry,
            cash_amount_rial=1_000,
            created_by=actor,
        )
    with patch(
        "django.utils.timezone.now",
        return_value=datetime(2026, 12, 5, 22, 30, tzinfo=UTC),
    ):
        CashboxMovement.objects.create(
            direction=CashboxMovement.Direction.IN,
            movement_type=CashboxMovement.MovementType.ADJUSTMENT,
            amount_rial=500,
            source_key="wd-tz-before-local-day",
            reason="Opening balance before clinic day",
            created_by=actor,
        )
    with patch("django.utils.timezone.now", return_value=datetime(2026, 12, 5, 23, 30, tzinfo=UTC)):
        CashboxMovement.objects.create(
            direction=CashboxMovement.Direction.IN,
            movement_type=CashboxMovement.MovementType.ADJUSTMENT,
            amount_rial=1_000,
            source_key="wd-tz-first-clinic-day",
            reason="Cash movement after UTC midnight",
            created_by=actor,
        )
    with patch(
        "django.utils.timezone.now",
        return_value=datetime(2026, 12, 6, 22, 30, tzinfo=UTC),
    ):
        CashboxMovement.objects.create(
            direction=CashboxMovement.Direction.IN,
            movement_type=CashboxMovement.MovementType.ADJUSTMENT,
            amount_rial=2_000,
            source_key="wd-tz-last-clinic-day",
            reason="Cash movement before clinic midnight",
            created_by=actor,
        )

    totals = capture_workday_totals(date(2026, 12, 6))

    assert totals["patient_ledger_entry_count"] == 1
    assert totals["patient_receipt_count"] == 1
    assert totals["patient_receipt_amount_rial"] == 1_000
    assert totals["patient_payment_count"] == 1
    assert totals["patient_payment_cash_rial"] == 1_000
    assert totals["cashbox_in_rial"] == 3_000
    assert totals["cashbox_opening_balance_rial"] == 500
    assert totals["cashbox_closing_balance_rial"] == 3_500
