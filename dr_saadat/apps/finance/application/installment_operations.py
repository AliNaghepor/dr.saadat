"""Patient-scoped installment commands over the authoritative ledger."""

from datetime import date
from typing import Any
from uuid import UUID

from django.db import transaction

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.finance.application.cashbox import record_patient_payment
from dr_saadat.apps.finance.application.installments import (
    InstallmentInputInvalid,
    InstallmentReferenceUnavailable,
    _require_permission,
    allocate_installment_payment,
    create_installment_plan,
)
from dr_saadat.apps.finance.application.ledger import allocate_patient_credit
from dr_saadat.apps.finance.application.patient_summary import patient_summary
from dr_saadat.apps.finance.models import (
    PatientAccount,
    PatientInstallmentPlan,
    PatientLedgerEntry,
)
from dr_saadat.apps.workdays.application.commands import assert_workday_open


def _account(patient_id: UUID) -> PatientAccount:
    account = PatientAccount.objects.select_for_update().filter(patient_id=patient_id).first()
    if account is None:
        raise InstallmentReferenceUnavailable("Patient financial account not found.")
    return account


@transaction.atomic
def open_patient_installment_plan(
    *,
    patient_id: UUID,
    obligation_entry_id: UUID,
    due_dates: list[date],
    actor: Any,
    request: Any = None,
    notes: str = "",
) -> PatientInstallmentPlan:
    """Schedule an entirely outstanding obligation without posting new money."""
    _require_permission(actor, "patients.read")
    _require_permission(actor, "finance.create_installment_plan")
    assert_workday_open()
    account = _account(patient_id)
    obligation = PatientLedgerEntry.objects.filter(
        pk=obligation_entry_id,
        account=account,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
    ).first()
    if obligation is None:
        raise InstallmentReferenceUnavailable("Patient obligation not found.")
    if obligation.allocations_as_obligation.exists():
        raise InstallmentInputInvalid("Partially settled obligations require reconciliation.")
    reserved = patient_summary(patient_id)["installment_remaining_rial"]
    if obligation.amount_rial > account.balance_rial - reserved:
        raise InstallmentInputInvalid("Schedule exceeds the patient's unscheduled debt.")
    plan = create_installment_plan(
        obligation_entry_id=obligation.pk,
        installment_count=len(due_dates),
        due_dates=due_dates,
        actor=actor,
        reason=notes,
    )
    record_event(
        action="installment_plan.created",
        module="finance",
        actor=actor,
        object_type="installment_plan",
        object_id=str(plan.pk),
        request=request,
        after_data={
            "patient_id": str(patient_id),
            "amount_rial": obligation.amount_rial,
            "installment_count": len(due_dates),
        },
    )
    return plan


@transaction.atomic
def pay_patient_installment_plan(
    *,
    patient_id: UUID,
    plan_id: UUID,
    revision_id: UUID,
    installment_id: UUID | None,
    actor: Any,
    payment: dict[str, Any],
    request: Any = None,
) -> dict[str, Any]:
    """Record one receipt, then map it to one due item or the full current plan."""
    for permission in (
        "patients.read",
        "finance.allocate_installment_payment",
        "finance.patient_payment.record",
    ):
        _require_permission(actor, permission)
    assert_workday_open()
    account = _account(patient_id)
    plan = (
        PatientInstallmentPlan.objects.select_for_update()
        .filter(
            pk=plan_id,
            account=account,
        )
        .first()
    )
    if plan is None:
        raise InstallmentReferenceUnavailable("Patient installment plan not found.")
    revision = plan.revisions.order_by("-revision_number").first()
    if revision is None or revision.pk != revision_id:
        raise InstallmentInputInvalid("The installment schedule has changed; reload it.")
    rows = list(revision.installments.order_by("sequence"))
    if installment_id is not None:
        rows = [row for row in rows if row.pk == installment_id]
        if not rows:
            raise InstallmentReferenceUnavailable("Current installment not found.")
    remaining = [(row, row.remaining_amount_rial) for row in rows]
    due = sum(amount for _, amount in remaining)
    total = sum(
        payment.get(name, 0)
        for name in (
            "cash_amount_rial",
            "card_amount_rial",
            "transfer_amount_rial",
            "salary_amount_rial",
        )
    )
    if total <= 0 or total > due or (installment_id is None and total != due):
        raise InstallmentInputInvalid(
            "Payment must match the selected outstanding installment amount."
        )
    if account.balance_rial < patient_summary(patient_id)["installment_remaining_rial"]:
        raise InstallmentInputInvalid(
            "Existing payments or discounts require reconciliation first."
        )
    entry, tender, _ = record_patient_payment(
        patient_id=patient_id,
        actor=actor,
        request=request,
        installment_payment=True,
        **payment,
    )
    allocation = allocate_patient_credit(
        credit_entry_id=entry.pk,
        obligation_entry_id=plan.obligation_entry_id,
        amount_rial=total,
        actor=actor,
        source_key=f"installment:{entry.pk}",
    )
    left = total
    mapping_ids = []
    for row, amount in remaining:
        applied = min(left, amount)
        if applied:
            mapping = allocate_installment_payment(
                installment_id=row.pk,
                ledger_allocation_id=allocation.pk,
                amount_rial=applied,
                actor=actor,
                source_key=f"{entry.pk}:{row.pk}",
            )
            mapping_ids.append(str(mapping.pk))
            left -= applied
    if left:
        raise InstallmentInputInvalid("Payment could not be fully allocated.")
    record_event(
        action="installment_plan.paid",
        module="finance",
        actor=actor,
        object_type="installment_plan",
        object_id=str(plan.pk),
        request=request,
        after_data={
            "patient_id": str(patient_id),
            "ledger_entry_id": str(entry.pk),
            "amount_rial": total,
            "mapping_ids": mapping_ids,
        },
    )
    return {
        "ledger_entry_id": str(entry.pk),
        "tracking_serial": tender.tracking_serial,
        "amount_rial": total,
        "mapping_ids": mapping_ids,
    }
