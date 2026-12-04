"""Workday lifecycle, immutable snapshots and closed-day write guards."""

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.utils import timezone
from rest_framework.test import APIClient

from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.treatments.models import TreatmentItem, TreatmentSession
from dr_saadat.apps.workdays.application.commands import (
    WorkdayStateConflict,
    assert_workday_open,
    capture_treatment_financial_snapshot,
    close_workday,
    get_or_create_workday,
    reopen_workday,
)
from dr_saadat.apps.workdays.models import (
    TreatmentFinancialSnapshot,
    Workday,
    WorkdayCloseSnapshot,
    WorkdayEvent,
)

User = get_user_model()


def _admin() -> tuple[object, APIClient]:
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


def _manager_with_permissions(*codes: str) -> tuple[object, APIClient]:
    count = User.objects.count() + 1
    user = User.objects.create_user(
        username=f"workday-manager-{count}",
        password="Strong-test-password-123",
    )
    profile = IdentityProfile.objects.create(user=user)
    permission_rows = [
        PermissionCode.objects.get_or_create(
            code=code, defaults={"description": f"Test permission {code}"}
        )[0]
        for code in codes
    ]
    role = Role.objects.create(code=f"workday_manager_{count}", name="Workday manager")
    role.permissions.set(permission_rows)
    manager_role = Role.objects.create(code=f"manager_{count}", name="Manager")
    manager_role.permissions.set(permission_rows)
    profile.roles.add(role, manager_role)
    client = APIClient()
    client.force_authenticate(user=user)
    return user, client


def _completed_treatment(actor: object, *, service_date: date) -> TreatmentItem:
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
    user, client = _admin()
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
    assert "financial snapshot" in str(response.data).lower()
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
    _, client = _manager_with_permissions("workday.close")
    profile = IdentityProfile.objects.get(user__username__startswith="workday-manager-")
    profile.roles.filter(code__startswith="manager_").delete()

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
