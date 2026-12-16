"""Regression tests for patient installment plans and revisions."""

from datetime import date
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, transaction
from rest_framework.test import APIClient

from dr_saadat.apps.finance.application.installments import (
    InstallmentInputInvalid,
    allocate_installment_payment,
    create_installment_plan,
    revise_installment_plan,
)
from dr_saadat.apps.finance.application.ledger import allocate_patient_credit, post_patient_entry
from dr_saadat.apps.finance.models import (
    PatientInstallment,
    PatientInstallmentPayment,
    PatientInstallmentPlan,
    PatientInstallmentPlanRevision,
    PatientLedgerEntry,
)
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.patients.models import Patient

User = get_user_model()
DUE_DATES = [date(2027, 1, 1), date(2027, 2, 1), date(2027, 3, 1)]


def _actor() -> Any:
    count = User.objects.count() + 1
    user = User.objects.create_superuser(
        username=f"installment-test-{count}",
        email=f"installment-test-{count}@example.test",
        password="Strong-test-password-123",
    )
    IdentityProfile.objects.create(user=user)
    return user


def _patient(actor: Any) -> Patient:
    count = Patient.objects.count() + 1
    return Patient.objects.create(
        file_number=f"{count:08d}",
        alternate_identifier=f"FIN-INST-{count}",
        first_name="Installment",
        last_name=f"Patient {count}",
        created_by=actor,
        updated_by=actor,
    )


def _entry(actor: Any, patient: Patient, entry_type: str, amount: int, source: str) -> Any:
    return post_patient_entry(
        patient_id=patient.pk,
        entry_type=entry_type,
        amount_rial=amount,
        actor=actor,
        source_key=source,
    )


@pytest.mark.django_db
def test_installment_plan_identity_is_immutable_in_model_and_database() -> None:
    actor = _actor()
    patient = _patient(actor)
    obligation = _entry(
        actor, patient, PatientLedgerEntry.EntryType.OBLIGATION, 3_000, "inst:immutable-plan"
    )
    plan = create_installment_plan(
        obligation_entry_id=obligation.pk,
        installment_count=3,
        due_dates=DUE_DATES,
        actor=actor,
    )

    plan.created_by = actor
    with pytest.raises(ValueError, match="identity is immutable"):
        plan.save()
    with pytest.raises(ValueError, match="identity is immutable"):
        plan.delete()

    with pytest.raises(DatabaseError), transaction.atomic():
        PatientInstallmentPlan.objects.filter(pk=plan.pk).update(created_by=actor)


@pytest.mark.django_db(transaction=True)
def test_installment_rows_cannot_be_appended_after_schedule_commit() -> None:
    actor = _actor()
    patient = _patient(actor)
    obligation = _entry(
        actor, patient, PatientLedgerEntry.EntryType.OBLIGATION, 3_000, "inst:immutable-schedule"
    )
    plan = create_installment_plan(
        obligation_entry_id=obligation.pk,
        installment_count=3,
        due_dates=DUE_DATES,
        actor=actor,
    )
    revision = plan.revisions.get(revision_number=1)

    with pytest.raises(DatabaseError), transaction.atomic():
        PatientInstallment.objects.create(
            revision=revision,
            sequence=4,
            amount_rial=1,
            due_date=date(2027, 4, 1),
        )


@pytest.mark.django_db
def test_installment_plan_splits_principal_in_whole_rial_and_records_down_payment() -> None:
    actor = _actor()
    patient = _patient(actor)
    obligation = _entry(
        actor, patient, PatientLedgerEntry.EntryType.OBLIGATION, 10_001, "inst:obligation:1"
    )
    receipt = _entry(actor, patient, PatientLedgerEntry.EntryType.RECEIPT, 1_000, "inst:receipt:1")
    down_payment = allocate_patient_credit(
        credit_entry_id=receipt.pk,
        obligation_entry_id=obligation.pk,
        amount_rial=1_000,
        actor=actor,
        source_key="inst:down-payment:1",
    )

    plan = create_installment_plan(
        obligation_entry_id=obligation.pk,
        installment_count=3,
        due_dates=DUE_DATES,
        down_payment_rial=1_000,
        down_payment_allocation_id=down_payment.pk,
        actor=actor,
    )

    revision = plan.revisions.get(revision_number=1)
    installments = list(revision.installments.all())
    assert [item.amount_rial for item in installments] == [3_001, 3_000, 3_000]
    assert sum(item.amount_rial for item in installments) == 9_001
    assert revision.down_payment_rial == 1_000
    assert revision.down_payment_allocation_id == down_payment.pk
    assert PatientInstallmentPlanRevision.objects.filter(plan=plan).count() == 1

    with pytest.raises(InstallmentInputInvalid, match="down-payment allocation"):
        allocate_installment_payment(
            installment_id=installments[0].pk,
            ledger_allocation_id=down_payment.pk,
            amount_rial=1,
            actor=actor,
            source_key="inst:down-payment-double-map",
        )


@pytest.mark.django_db
def test_installment_payment_maps_existing_ledger_allocation_without_double_posting() -> None:
    actor = _actor()
    patient = _patient(actor)
    obligation = _entry(
        actor, patient, PatientLedgerEntry.EntryType.OBLIGATION, 9_000, "inst:obligation:2"
    )
    receipt = _entry(actor, patient, PatientLedgerEntry.EntryType.RECEIPT, 2_000, "inst:receipt:2")
    allocation = allocate_patient_credit(
        credit_entry_id=receipt.pk,
        obligation_entry_id=obligation.pk,
        amount_rial=2_000,
        actor=actor,
        source_key="inst:allocation:2",
    )
    balance_before = patient.financial_account.balance_rial
    plan = create_installment_plan(
        obligation_entry_id=obligation.pk,
        installment_count=3,
        due_dates=DUE_DATES,
        actor=actor,
    )
    first = plan.revisions.get(revision_number=1).installments.get(sequence=1)

    payment = allocate_installment_payment(
        installment_id=first.pk,
        ledger_allocation_id=allocation.pk,
        amount_rial=1_250,
        actor=actor,
        source_key="inst:payment:2",
    )

    first.refresh_from_db()
    patient.financial_account.refresh_from_db()
    assert payment.amount_rial == 1_250
    assert first.paid_amount_rial == 1_250
    assert first.remaining_amount_rial == 1_750
    assert first.status == "partial"
    assert patient.financial_account.balance_rial == balance_before
    assert PatientInstallmentPayment.objects.count() == 1


@pytest.mark.django_db
def test_revision_is_append_only_and_carries_paid_amount_into_new_schedule() -> None:
    actor = _actor()
    patient = _patient(actor)
    obligation = _entry(
        actor, patient, PatientLedgerEntry.EntryType.OBLIGATION, 9_000, "inst:obligation:3"
    )
    receipt = _entry(actor, patient, PatientLedgerEntry.EntryType.RECEIPT, 1_000, "inst:receipt:3")
    allocation = allocate_patient_credit(
        credit_entry_id=receipt.pk,
        obligation_entry_id=obligation.pk,
        amount_rial=1_000,
        actor=actor,
        source_key="inst:allocation:3",
    )
    plan = create_installment_plan(
        obligation_entry_id=obligation.pk,
        installment_count=3,
        due_dates=DUE_DATES,
        actor=actor,
    )
    first = plan.revisions.get(revision_number=1).installments.get(sequence=1)
    allocate_installment_payment(
        installment_id=first.pk,
        ledger_allocation_id=allocation.pk,
        amount_rial=1_000,
        actor=actor,
        source_key="inst:payment:3",
    )

    revision = revise_installment_plan(
        plan_id=plan.pk,
        installment_count=2,
        due_dates=[date(2027, 4, 1), date(2027, 5, 1)],
        reason="توافق جدید برای بازپرداخت",
        actor=actor,
    )

    new_installments = list(revision.installments.all())
    assert revision.revision_number == 2
    assert revision.reason == "توافق جدید برای بازپرداخت"
    assert [item.amount_rial for item in new_installments] == [4_500, 4_500]
    assert sum(item.paid_amount_rial for item in new_installments) == 1_000
    assert new_installments[0].remaining_amount_rial == 3_500
    assert plan.revisions.count() == 2
    assert first.paid_amount_rial == 1_000


@pytest.mark.django_db
def test_installment_payment_cannot_exceed_allocation_or_installment_capacity() -> None:
    actor = _actor()
    patient = _patient(actor)
    obligation = _entry(
        actor, patient, PatientLedgerEntry.EntryType.OBLIGATION, 3_000, "inst:obligation:4"
    )
    receipt = _entry(actor, patient, PatientLedgerEntry.EntryType.RECEIPT, 2_000, "inst:receipt:4")
    allocation = allocate_patient_credit(
        credit_entry_id=receipt.pk,
        obligation_entry_id=obligation.pk,
        amount_rial=2_000,
        actor=actor,
        source_key="inst:allocation:4",
    )
    plan = create_installment_plan(
        obligation_entry_id=obligation.pk,
        installment_count=3,
        due_dates=DUE_DATES,
        actor=actor,
    )
    first = plan.revisions.get(revision_number=1).installments.get(sequence=1)

    with pytest.raises(InstallmentInputInvalid, match="exceeds the installment"):
        allocate_installment_payment(
            installment_id=first.pk,
            ledger_allocation_id=allocation.pk,
            amount_rial=1_001,
            actor=actor,
        )
    assert PatientInstallmentPayment.objects.count() == 0


@pytest.mark.django_db
def test_revision_requires_reason_and_authorized_actor() -> None:
    actor = _actor()
    patient = _patient(actor)
    obligation = _entry(
        actor, patient, PatientLedgerEntry.EntryType.OBLIGATION, 3_000, "inst:obligation:5"
    )
    plan = create_installment_plan(
        obligation_entry_id=obligation.pk,
        installment_count=3,
        due_dates=DUE_DATES,
        actor=actor,
    )
    with pytest.raises(InstallmentInputInvalid, match="revision reason"):
        revise_installment_plan(
            plan_id=plan.pk,
            installment_count=3,
            due_dates=DUE_DATES,
            reason=" ",
            actor=actor,
        )

    unauthorized = User.objects.create_user(
        username="installment-no-permission",
        email="installment-no-permission@example.test",
        password="Strong-test-password-123",
    )
    with pytest.raises(PermissionDenied):
        revise_installment_plan(
            plan_id=plan.pk,
            installment_count=3,
            due_dates=DUE_DATES,
            reason="unauthorized change",
            actor=unauthorized,
        )
    assert plan.revisions.count() == 1


@pytest.mark.django_db
def test_payments_cannot_be_added_to_a_superseded_revision() -> None:
    actor = _actor()
    patient = _patient(actor)
    obligation = _entry(
        actor, patient, PatientLedgerEntry.EntryType.OBLIGATION, 9_000, "inst:obligation:stale"
    )
    receipt = _entry(
        actor, patient, PatientLedgerEntry.EntryType.RECEIPT, 2_000, "inst:receipt:stale"
    )
    allocation = allocate_patient_credit(
        credit_entry_id=receipt.pk,
        obligation_entry_id=obligation.pk,
        amount_rial=2_000,
        actor=actor,
        source_key="inst:allocation:stale",
    )
    plan = create_installment_plan(
        obligation_entry_id=obligation.pk,
        installment_count=3,
        due_dates=DUE_DATES,
        actor=actor,
    )
    old_installment = plan.revisions.get(revision_number=1).installments.get(sequence=1)
    revise_installment_plan(
        plan_id=plan.pk,
        installment_count=2,
        due_dates=[date(2027, 4, 1), date(2027, 5, 1)],
        reason="تغییر برنامه پرداخت",
        actor=actor,
    )

    with pytest.raises(InstallmentInputInvalid, match="current plan revision"):
        allocate_installment_payment(
            installment_id=old_installment.pk,
            ledger_allocation_id=allocation.pk,
            amount_rial=500,
            actor=actor,
            source_key="inst:payment:stale-revision",
        )
    assert PatientInstallmentPayment.objects.count() == 0


@pytest.mark.django_db(transaction=True)
def test_database_rejects_payment_on_a_superseded_revision() -> None:
    actor = _actor()
    patient = _patient(actor)
    obligation = _entry(
        actor, patient, PatientLedgerEntry.EntryType.OBLIGATION, 9_000, "inst:obligation:stale-db"
    )
    receipt = _entry(
        actor, patient, PatientLedgerEntry.EntryType.RECEIPT, 2_000, "inst:receipt:stale-db"
    )
    allocation = allocate_patient_credit(
        credit_entry_id=receipt.pk,
        obligation_entry_id=obligation.pk,
        amount_rial=2_000,
        actor=actor,
        source_key="inst:allocation:stale-db",
    )
    plan = create_installment_plan(
        obligation_entry_id=obligation.pk,
        installment_count=3,
        due_dates=DUE_DATES,
        actor=actor,
    )
    old_installment = plan.revisions.get(revision_number=1).installments.get(sequence=1)
    revise_installment_plan(
        plan_id=plan.pk,
        installment_count=2,
        due_dates=[date(2027, 4, 1), date(2027, 5, 1)],
        reason="تغییر برنامه پرداخت",
        actor=actor,
    )

    with pytest.raises(DatabaseError), transaction.atomic():
        PatientInstallmentPayment.objects.create(
            installment=old_installment,
            ledger_allocation=allocation,
            amount_rial=500,
            allocated_by=actor,
            source_key="inst:payment:stale-db",
        )


@pytest.mark.django_db
def test_current_installment_schedule_api_is_patient_scoped_and_permissioned() -> None:
    actor = _actor()
    patient = _patient(actor)
    other_patient = _patient(actor)
    obligation = _entry(
        actor, patient, PatientLedgerEntry.EntryType.OBLIGATION, 9_000, "inst:api:obligation"
    )
    other_obligation = _entry(
        actor, other_patient, PatientLedgerEntry.EntryType.OBLIGATION, 3_000, "inst:api:other"
    )
    plan = create_installment_plan(
        obligation_entry_id=obligation.pk,
        installment_count=3,
        due_dates=DUE_DATES,
        actor=actor,
    )
    create_installment_plan(
        obligation_entry_id=other_obligation.pk,
        installment_count=3,
        due_dates=DUE_DATES,
        actor=actor,
    )
    receipt = _entry(
        actor, patient, PatientLedgerEntry.EntryType.RECEIPT, 1_000, "inst:api:receipt"
    )
    allocation = allocate_patient_credit(
        credit_entry_id=receipt.pk,
        obligation_entry_id=obligation.pk,
        amount_rial=1_000,
        actor=actor,
        source_key="inst:api:allocation",
    )
    old_row = plan.revisions.get(revision_number=1).installments.get(sequence=1)
    allocate_installment_payment(
        installment_id=old_row.pk,
        ledger_allocation_id=allocation.pk,
        amount_rial=1_000,
        actor=actor,
    )
    revision = revise_installment_plan(
        plan_id=plan.pk,
        installment_count=2,
        due_dates=DUE_DATES[:2],
        reason="Test revised schedule",
        actor=actor,
    )

    user = User.objects.create_user(username="inst-api-reader", password="Strong-test-password-123")
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(code="inst_api_reader", name="Installment API reader")
    role.permissions.add(PermissionCode.objects.get(code="patients.read"))
    profile.roles.add(role)
    path = f"/api/v1/patients/{patient.pk}/installments/"
    client = APIClient()
    client.force_authenticate(user=user)
    assert client.get(path).status_code == 403
    role.permissions.add(PermissionCode.objects.get(code="finance.view_installment_plan"))
    client.force_authenticate(user=User.objects.get(pk=user.pk))
    response = client.get(path)
    assert response.status_code == 200, response.data
    assert response.data["count"] == 1
    schedule = response.data["results"][0]
    assert schedule["plan_id"] == str(plan.pk)
    assert schedule["id"] == str(revision.pk)
    assert schedule["revision_number"] == 2
    assert schedule["installment_count"] == 2
    assert [row["amount_rial"] for row in schedule["installments"]] == [4_500, 4_500]
    assert [row["paid_amount_rial"] for row in schedule["installments"]] == [1_000, 0]
    assert sum(row["remaining_amount_rial"] for row in schedule["installments"]) == 8_000
    assert schedule["installments"][0]["status"] == "partial"
    assert client.get(path, {"patient_id": str(other_patient.pk)}).status_code == 400
    assert client.get("/api/v1/finance/installments/").status_code == 404
    assert client.post(path, {}, format="json").status_code == 405

    role.permissions.remove(PermissionCode.objects.get(code="patients.read"))
    client.force_authenticate(user=User.objects.get(pk=user.pk))
    assert client.get(path).status_code == 403


@pytest.mark.django_db
def test_installment_commands_record_one_receipt_and_reject_duplicate_or_wrong_patient() -> None:
    actor = _actor()
    patient = _patient(actor)
    other_patient = _patient(actor)
    obligation = _entry(
        actor, patient, PatientLedgerEntry.EntryType.OBLIGATION, 9_000, "inst:cmd:obligation"
    )
    client = APIClient()
    client.force_authenticate(user=actor)
    base = f"/api/v1/patients/{patient.pk}/installments/"
    create_body = {
        "obligation_entry_id": str(obligation.pk),
        "due_dates": [day.isoformat() for day in DUE_DATES],
        "notes": "Approved monthly plan",
    }
    assert (
        client.post(
            f"/api/v1/patients/{other_patient.pk}/installments/create/",
            create_body,
            format="json",
        ).status_code
        == 404
    )
    eligible = client.get(base + "eligible-obligations/")
    assert eligible.status_code == 200, eligible.data
    assert eligible.data["count"] == 1
    assert eligible.data["results"][0]["id"] == str(obligation.pk)
    response = client.post(base + "create/", create_body, format="json")
    assert response.status_code == 201, response.data
    assert client.get(base + "eligible-obligations/").data["count"] == 0
    plan = PatientInstallmentPlan.objects.get(pk=response.data["plan_id"])
    revision = plan.revisions.get(revision_number=1)
    assert revision.reason == "Approved monthly plan"
    first = revision.installments.get(sequence=1)
    assert client.post(base + "create/", create_body, format="json").status_code == 400
    assert patient.financial_account.balance_rial == 9_000

    pay_url = base + f"{plan.pk}/pay/"
    body = {
        "revision_id": str(revision.pk),
        "installment_id": str(first.pk),
        "cash_amount_rial": 1_000,
        "card_amount_rial": 0,
        "source_key": "inst:cmd:pay1",
    }
    response = client.post(pay_url, body, format="json")
    assert response.status_code == 201, response.data
    first_receipt = response.data
    assert first_receipt["tracking_serial"] >= 1
    assert first.remaining_amount_rial == 2_000
    patient.financial_account.refresh_from_db()
    assert patient.financial_account.balance_rial == 8_000
    assert client.post(pay_url, body, format="json").status_code == 409
    wrong_patient = f"/api/v1/patients/{other_patient.pk}/installments/{plan.pk}/pay/"
    assert client.post(wrong_patient, body, format="json").status_code == 404

    full = {
        "revision_id": str(revision.pk),
        "cash_amount_rial": 8_000,
        "card_amount_rial": 0,
        "source_key": "inst:cmd:pay-all",
    }
    invalid = {**full, "cash_amount_rial": 8_001}
    assert client.post(pay_url, invalid, format="json").status_code == 400
    response = client.post(pay_url, full, format="json")
    assert response.status_code == 201, response.data
    assert len(response.data["mapping_ids"]) == 3
    patient.financial_account.refresh_from_db()
    assert patient.financial_account.balance_rial == 0
    assert all(row.remaining_amount_rial == 0 for row in revision.installments.all())
    assert (
        PatientLedgerEntry.objects.filter(
            account=patient.financial_account,
            entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        ).count()
        == 2
    )
    from dr_saadat.apps.finance.models import CashboxMovement, PatientPaymentTender

    tenders = PatientPaymentTender.objects.filter(ledger_entry__account=patient.financial_account)
    assert tenders.count() == 2
    for receipt in (first_receipt, response.data):
        assert (
            tenders.get(ledger_entry_id=receipt["ledger_entry_id"]).tracking_serial
            == receipt["tracking_serial"]
        )
    assert response.data["tracking_serial"] > first_receipt["tracking_serial"]
    assert (
        CashboxMovement.objects.filter(
            patient_payment__ledger_entry__account=patient.financial_account,
        ).count()
        == 2
    )


@pytest.mark.django_db
def test_installment_write_permission_is_not_implied_by_read_permission() -> None:
    actor = _actor()
    patient = _patient(actor)
    user = User.objects.create_user(
        username="inst-api-read-only", password="Strong-test-password-123"
    )
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(code="inst_api_read_only", name="Installment reader")
    role.permissions.add(
        *PermissionCode.objects.filter(
            code__in=("patients.read", "finance.view_installment_plan"),
        )
    )
    profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    base = f"/api/v1/patients/{patient.pk}/installments/"
    assert client.get(base).status_code == 200
    assert client.get(base + "eligible-obligations/").status_code == 403
    assert client.post(base + "create/", {}, format="json").status_code == 403
    from uuid import uuid4

    assert client.post(base + f"{uuid4()}/pay/", {}, format="json").status_code == 403


@pytest.mark.django_db
def test_organization_due_report_returns_only_outstanding_current_rows_and_blocks_reception() -> (
    None
):
    from dr_saadat.apps.organizations.models import Organization

    actor = _actor()
    org = Organization.objects.create(
        name="Installment organization", created_by=actor, updated_by=actor
    )
    for n in range(2):
        patient = _patient(actor)
        patient.organization = org
        patient.save(update_fields=["organization"])
        obligation = _entry(
            actor, patient, PatientLedgerEntry.EntryType.OBLIGATION, 3000, f"orgdue-{n}"
        )
        create_installment_plan(
            obligation_entry_id=obligation.pk, installment_count=3, due_dates=DUE_DATES, actor=actor
        )
    client = APIClient()
    client.force_authenticate(actor)
    path = "/api/v1/finance/installments/organization-dues/"
    params = {"date_from": "2027-01-01", "date_to": "2027-01-01"}
    result = client.get(path, params)
    assert result.status_code == 200, result.data
    rows = result.data["results"]
    assert len(rows) == 1
    assert rows[0]["organization_id"] == org.pk
    assert rows[0]["patient_count"] == 2
    assert rows[0]["installment_count"] == 2
    assert rows[0]["due_rial"] == 2000
    detail = client.get(
        path,
        {
            key: str(value)
            for key, value in (
                {**params, "organization_id": org.pk, "due_date": "2027-01-01"}
            ).items()
        },
    )
    assert detail.status_code == 200, detail.data
    assert len(detail.data["results"]) == 2
    denied = User.objects.create_user(username="org-due-reception")
    profile = IdentityProfile.objects.create(user=denied)
    role, _ = Role.objects.get_or_create(code="receptionist", defaults={"name": "Reception"})
    profile.roles.add(role)
    client.force_authenticate(denied)
    assert client.get(path, params).status_code == 403


@pytest.mark.django_db
def test_partial_installment_plan_preserves_ledger_and_unscheduled_debt() -> None:
    actor = _actor()
    patient = _patient(actor)
    obligation = _entry(
        actor, patient, PatientLedgerEntry.EntryType.OBLIGATION, 9000, "inst:partial:debt"
    )
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
        amount_rial=2000,
        source_key="inst:partial:discount",
        reason="Approved ordinary adjustment",
        actor=actor,
    )
    initial_balance = 7000
    client = APIClient()
    client.force_authenticate(actor)
    base = f"/api/v1/patients/{patient.pk}/installments/"
    body = {
        "obligation_entry_id": str(obligation.pk),
        "due_dates": [day.isoformat() for day in DUE_DATES],
    }

    eligible = client.get(base + "eligible-obligations/")
    assert eligible.status_code == 200
    assert eligible.data["results"][0]["amount_rial"] == 9000
    assert eligible.data["results"][0]["max_principal_rial"] == initial_balance
    assert client.post(base + "create/", body, format="json").status_code == 400
    for invalid in [0, -1, 1, 7001, 9001]:
        assert (
            client.post(
                base + "create/", {**body, "principal_rial": invalid}, format="json"
            ).status_code
            == 400
        )
    created = client.post(base + "create/", {**body, "principal_rial": 5002}, format="json")
    assert created.status_code == 201, created.data
    plan = PatientInstallmentPlan.objects.get(pk=created.data["plan_id"])
    assert plan.principal_rial == 5002
    assert plan.account.entries.count() == 2
    assert plan.account.balance_rial == initial_balance
    assert client.get(base + "eligible-obligations/").data["count"] == 0
    assert (
        client.post(base + "create/", {**body, "principal_rial": 1000}, format="json").status_code
        == 400
    )
    initial = plan.revisions.get(revision_number=1)
    assert list(initial.installments.values_list("amount_rial", flat=True)) == [1668, 1667, 1667]
    revision = revise_installment_plan(
        plan_id=plan.pk,
        installment_count=2,
        due_dates=DUE_DATES[:2],
        actor=actor,
        reason="Approved schedule change",
    )
    assert list(revision.installments.values_list("amount_rial", flat=True)) == [2501, 2501]

    response = client.post(
        base + f"{plan.pk}/pay/",
        {
            "revision_id": str(revision.pk),
            "cash_amount_rial": 5002,
            "card_amount_rial": 0,
            "source_key": "inst:partial:payment",
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    plan.account.refresh_from_db()
    assert plan.account.balance_rial == 1998
    assert plan.account.entries.count() == 3
    assert list(revision.installments.values_list("amount_rial", flat=True)) == [2501, 2501]


@pytest.mark.django_db
def test_database_rejects_unbacked_partial_installment_principal() -> None:
    actor = _actor()
    patient = _patient(actor)
    debt = _entry(actor, patient, PatientLedgerEntry.EntryType.OBLIGATION, 9000, "inst:partial:db")
    with pytest.raises(DatabaseError, match="Chosen principal"), transaction.atomic():
        PatientInstallmentPlan.objects.create(
            account=debt.account, obligation_entry=debt, principal_rial=9001, created_by=actor
        )


@pytest.mark.django_db
def test_cancel_installment_releases_only_unpaid_reservation() -> None:
    from dr_saadat.apps.finance.application.patient_summary import patient_summary
    from dr_saadat.apps.organizations.models import Organization

    actor = _actor()
    patient = _patient(actor)
    other = _patient(actor)
    patient.organization = Organization.objects.create(
        name="Cancellation organization", created_by=actor, updated_by=actor
    )
    patient.save(update_fields=["organization"])
    reporting_range = {"date_from": DUE_DATES[0].isoformat(), "date_to": DUE_DATES[0].isoformat()}
    obligation = _entry(
        actor, patient, PatientLedgerEntry.EntryType.OBLIGATION, 9_000, "cancel:obligation"
    )
    client = APIClient()
    client.force_authenticate(user=actor)
    base = f"/api/v1/patients/{patient.pk}/installments/"
    response = client.post(
        base + "create/",
        {
            "obligation_entry_id": str(obligation.pk),
            "due_dates": [d.isoformat() for d in DUE_DATES],
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    plan = PatientInstallmentPlan.objects.get(pk=response.data["plan_id"])
    revision = plan.revisions.get()
    first = revision.installments.get(sequence=1)
    pay = f"{base}{plan.pk}/pay/"
    cancel = f"{base}{plan.pk}/installments/{first.pk}/cancel/"
    payload = {"revision_id": str(revision.pk), "reason": "Release unpaid reservation"}
    tender = {"revision_id": str(revision.pk), "cash_amount_rial": 1_000, "card_amount_rial": 0}
    response = client.post(
        pay, {**tender, "source_key": "cancel:paid", "installment_id": str(first.pk)}, format="json"
    )
    assert response.status_code == 201, response.data
    first_receipt_id = response.data["ledger_entry_id"]
    assert (
        client.post(
            cancel.replace(str(patient.pk), str(other.pk), 1), payload, format="json"
        ).status_code
        == 404
    )
    assert (
        client.post(cancel, {**payload, "revision_id": str(other.pk)}, format="json").status_code
        == 409
    )
    response = client.post(cancel, payload, format="json")
    assert response.status_code == 201, response.data
    assert response.data["cancelled_amount_rial"] == 2_000
    assert client.post(cancel, payload, format="json").data["id"] == response.data["id"]
    assert (
        client.post(cancel, {**payload, "reason": "Another reason"}, format="json").status_code
        == 409
    )
    cancelled = client.get(base).data["results"][0]["installments"][0]
    assert cancelled["status"] == "cancelled"
    assert cancelled["paid_amount_rial"] == 1_000
    assert cancelled["remaining_amount_rial"] == 0
    assert cancelled["has_linked_receipts"]
    summary = patient_summary(patient.pk)
    assert summary["installment_remaining_rial"] == 6_000
    assert summary["non_installment_debt_rial"] == 2_000
    org_dues = client.get("/api/v1/finance/installments/organization-dues/", reporting_range)
    assert org_dues.status_code == 200 and org_dues.data["count"] == 0
    dashboard = client.get("/api/v1/finance/reports/dashboard/", reporting_range)
    assert dashboard.status_code == 200, dashboard.data
    assert dashboard.data["cards"]["organization"] == {"count": 0, "amount": 0}

    assert PatientLedgerEntry.objects.filter(pk=first_receipt_id).exists()
    assert (
        client.post(
            pay,
            {**tender, "source_key": "cancel:blocked", "installment_id": str(first.pk)},
            format="json",
        ).status_code
        == 400
    )
    with pytest.raises(InstallmentInputInvalid, match="cannot be rescheduled"):
        revise_installment_plan(
            plan_id=plan.pk, installment_count=3, due_dates=DUE_DATES, reason="Reprice", actor=actor
        )
    response = client.post(
        pay, {**tender, "cash_amount_rial": 6_000, "source_key": "cancel:pay-all"}, format="json"
    )
    assert response.status_code == 201, response.data
    assert len(response.data["mapping_ids"]) == 2
    patient.financial_account.refresh_from_db()
    assert patient.financial_account.balance_rial == 2_000


@pytest.mark.django_db(transaction=True)
def test_cancel_and_full_payment_serialize_on_the_same_installment() -> None:
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from django.db import connections

    from dr_saadat.apps.finance.application.installment_operations import (
        cancel_installment_remainder,
        pay_patient_installment_plan,
    )

    actor = _actor()
    patient = _patient(actor)
    obligation = _entry(
        actor, patient, PatientLedgerEntry.EntryType.OBLIGATION, 3_000, "race:obligation"
    )
    plan = create_installment_plan(
        obligation_entry_id=obligation.pk, installment_count=3, due_dates=DUE_DATES, actor=actor
    )
    revision = plan.revisions.get()
    first = revision.installments.get(sequence=1)
    barrier = Barrier(2)
    scope = {
        "patient_id": patient.pk,
        "plan_id": plan.pk,
        "revision_id": revision.pk,
        "installment_id": first.pk,
    }

    def run(operation: str) -> str:
        try:
            local_actor = User.objects.get(pk=actor.pk)
            barrier.wait(timeout=10)
            if operation == "cancel":
                cancel_installment_remainder(
                    **scope, reason="Release unpaid portion", actor=local_actor
                )
            else:
                pay_patient_installment_plan(
                    **scope,
                    actor=local_actor,
                    payment={
                        "cash_amount_rial": 1_000,
                        "card_amount_rial": 0,
                        "source_key": "race:pay",
                    },
                )
            return operation
        except InstallmentInputInvalid:
            return "rejected"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(run, ("cancel", "pay")))
    assert outcomes in (["cancel", "rejected"], ["rejected", "pay"])
    first.refresh_from_db()
    assert first.remaining_amount_rial == 0
    assert (first.cancelled_amount_rial, first.paid_amount_rial) in ((1_000, 0), (0, 1_000))


@pytest.mark.django_db(transaction=True)
def test_account_installment_spans_services_without_changing_balance() -> None:
    from dr_saadat.apps.finance.application.patient_summary import patient_summary

    actor = _actor()
    patient = _patient(actor)
    for index in range(10):
        _entry(
            actor,
            patient,
            PatientLedgerEntry.EntryType.OBLIGATION,
            10_000_000,
            f"inst:account:debt:{index}",
        )
    client = APIClient()
    client.force_authenticate(actor)
    base = f"/api/v1/patients/{patient.pk}/installments/"
    assert client.get(base + "capacity/").data["non_installment_debt_rial"] == 100_000_000
    body = {
        "principal_rial": 60_000_000,
        "due_dates": [day.isoformat() for day in DUE_DATES],
        "creation_key": "aggregate-test",
    }
    created = client.post(base + "create/", body, format="json")
    assert created.status_code == 201, created.data
    plan = PatientInstallmentPlan.objects.get(pk=created.data["plan_id"])
    assert plan.obligation_entry_id is None
    assert plan.account.entries.count() == 10
    assert patient_summary(patient.pk)["balance_rial"] == 100_000_000
    assert patient_summary(patient.pk)["non_installment_debt_rial"] == 40_000_000
    assert patient_summary(patient.pk)["installment_remaining_rial"] == 60_000_000
    retry = client.post(base + "create/", body, format="json")
    assert retry.status_code == 201, retry.data
    assert retry.data == created.data
    invalid = client.post(
        base + "create/",
        {**body, "principal_rial": 40_000_001, "creation_key": "too-much"},
        format="json",
    )
    assert invalid.status_code == 400
    revision = plan.revisions.get(revision_number=1)
    first = revision.installments.get(sequence=1)
    paid = client.post(
        base + f"{plan.pk}/pay/",
        {
            "revision_id": str(revision.pk),
            "installment_id": str(first.pk),
            "cash_amount_rial": 20_000_000,
            "card_amount_rial": 0,
            "source_key": "inst:account:payment",
        },
        format="json",
    )
    assert paid.status_code == 201, paid.data
    assert first.remaining_amount_rial == 0
    assert first.payments.count() == 2
    assert plan.account.entries.count() == 11
    assert patient_summary(patient.pk)["balance_rial"] == 80_000_000
    assert patient_summary(patient.pk)["installment_remaining_rial"] == 40_000_000
    assert patient_summary(patient.pk)["non_installment_debt_rial"] == 40_000_000
