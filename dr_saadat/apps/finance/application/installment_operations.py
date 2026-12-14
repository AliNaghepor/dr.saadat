"""Patient-scoped installment commands over the authoritative ledger."""

from datetime import date
from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import OuterRef, Subquery, Sum

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.finance.application.cashbox import record_patient_payment
from dr_saadat.apps.finance.application.installments import (
    InstallmentInputInvalid,
    InstallmentReferenceUnavailable,
    _require_permission,
    allocate_installment_payment,
    create_account_installment_plan,
    create_installment_plan,
)
from dr_saadat.apps.finance.application.ledger import allocate_patient_credit
from dr_saadat.apps.finance.application.patient_summary import patient_summary
from dr_saadat.apps.finance.models import (
    PatientAccount,
    PatientInstallment,
    PatientInstallmentCancellation,
    PatientInstallmentPlan,
    PatientInstallmentPlanRevision,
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
    due_dates: list[date],
    obligation_entry_id: UUID | None = None,
    actor: Any,
    request: Any = None,
    notes: str = "",
    principal_rial: int | None = None,
    creation_key: str = "",
) -> PatientInstallmentPlan:
    """Schedule account debt; retain legacy single-obligation API compatibility."""
    _require_permission(actor, "patients.read")
    _require_permission(actor, "finance.create_installment_plan")
    assert_workday_open()
    account = _account(patient_id)
    if obligation_entry_id is None:
        if principal_rial is None:
            raise InstallmentInputInvalid("An explicit account principal is required.")
        existed = PatientInstallmentPlan.objects.filter(
            account=account, creation_key=creation_key.strip()
        ).exists()
        plan = create_account_installment_plan(
            account_id=account.pk,
            principal_rial=principal_rial,
            due_dates=due_dates,
            actor=actor,
            creation_key=creation_key,
            reason=notes,
        )
        if not existed:
            record_event(
                action="installment_plan.created",
                module="finance",
                actor=actor,
                object_type="installment_plan",
                object_id=str(plan.pk),
                request=request,
                after_data={
                    "patient_id": str(patient_id),
                    "amount_rial": principal_rial,
                    "installment_count": len(due_dates),
                },
            )
        return plan
    if creation_key:
        raise InstallmentInputInvalid("Creation keys are only supported for account plans.")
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
    scheduled_amount = obligation.amount_rial if principal_rial is None else principal_rial
    if scheduled_amount > account.balance_rial - reserved:
        raise InstallmentInputInvalid("Schedule exceeds the patient's unscheduled debt.")
    plan = create_installment_plan(
        obligation_entry_id=obligation.pk,
        installment_count=len(due_dates),
        due_dates=due_dates,
        actor=actor,
        reason=notes,
        principal_rial=principal_rial,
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
            "amount_rial": scheduled_amount,
            "installment_count": len(due_dates),
        },
    )
    return plan


def _account_payment_targets(account: PatientAccount, amount: int) -> list[tuple[UUID, int]]:
    """Choose existing obligations FIFO; keep legacy scheduled amounts reserved.

    Net ordinary debt is checked under the account lock separately. Allocations
    are settlement links, never additional postings.
    """
    latest = (
        PatientInstallmentPlanRevision.objects.filter(plan_id=OuterRef("revision__plan_id"))
        .order_by("-revision_number")
        .values("pk")[:1]
    )
    legacy_rows = (
        PatientInstallment.objects.filter(
            revision__plan__account=account,
            revision__plan__obligation_entry__isnull=False,
            revision_id=Subquery(latest),
            cancellation__isnull=True,
        )
        .annotate(mapped=Sum("payments__amount_rial"))
        .values_list(
            "revision__plan__obligation_entry_id",
            "amount_rial",
            "carried_paid_amount_rial",
            "mapped",
        )
    )
    reserved: dict[UUID, int] = {}
    for obligation_id, principal, carried, mapped in legacy_rows:
        reserved[obligation_id] = reserved.get(obligation_id, 0) + max(
            0, principal - carried - (mapped or 0)
        )
    obligations = (
        PatientLedgerEntry.objects.filter(
            account=account, entry_type=PatientLedgerEntry.EntryType.OBLIGATION
        )
        .annotate(settled=Sum("allocations_as_obligation__amount_rial"))
        .order_by("created_at", "pk")
        .values_list("pk", "amount_rial", "settled")
    )
    remaining = amount
    targets: list[tuple[UUID, int]] = []
    for obligation_id, principal, settled in obligations:
        available = max(0, principal - (settled or 0) - reserved.get(obligation_id, 0))
        applied = min(remaining, available)
        if applied:
            targets.append((obligation_id, applied))
            remaining -= applied
        if not remaining:
            return targets
    raise InstallmentInputInvalid("Existing ledger allocations require reconciliation first.")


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
    targets = (
        [(plan.obligation_entry_id, total)]
        if plan.obligation_entry_id is not None
        else _account_payment_targets(account, total)
    )
    entry, tender, _ = record_patient_payment(
        patient_id=patient_id,
        actor=actor,
        request=request,
        installment_payment=True,
        **payment,
    )
    allocations = [
        allocate_patient_credit(
            credit_entry_id=entry.pk,
            obligation_entry_id=obligation_id,
            amount_rial=amount,
            actor=actor,
            source_key=f"installment:{entry.pk}:{obligation_id}",
        )
        for obligation_id, amount in targets
    ]
    mapping_ids: list[str] = []
    allocation_index = 0
    allocation_left = allocations[0].amount_rial
    left = total
    for row, amount in remaining:
        row_left = min(left, amount)
        while row_left:
            allocation = allocations[allocation_index]
            applied = min(row_left, allocation_left)
            mapping = allocate_installment_payment(
                installment_id=row.pk,
                ledger_allocation_id=allocation.pk,
                amount_rial=applied,
                actor=actor,
                source_key=f"{entry.pk}:{row.pk}:{allocation.pk}",
            )
            mapping_ids.append(str(mapping.pk))
            row_left -= applied
            left -= applied
            allocation_left -= applied
            if allocation_left == 0:
                allocation_index += 1
                if allocation_index < len(allocations):
                    allocation_left = allocations[allocation_index].amount_rial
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


@transaction.atomic
def cancel_installment_remainder(
    *,
    patient_id: UUID,
    plan_id: UUID,
    revision_id: UUID,
    installment_id: UUID,
    reason: str,
    actor: Any,
    request: Any = None,
) -> PatientInstallmentCancellation:
    """Release only the unpaid reservation, leaving the ledger and receipts intact."""
    _require_permission(actor, "patients.read")
    _require_permission(actor, "finance.revise_installment_plan")
    if not reason.strip() or len(reason.strip()) > 500:
        raise InstallmentInputInvalid("Provide a cancellation reason of 1–500 characters.")
    account = _account(patient_id)
    plan = (
        PatientInstallmentPlan.objects.select_for_update()
        .filter(pk=plan_id, account=account)
        .first()
    )
    if plan is None:
        raise InstallmentReferenceUnavailable("Patient installment plan not found.")
    current = plan.revisions.order_by("-revision_number").first()
    if current is None or current.pk != revision_id:
        raise InstallmentInputInvalid("The installment schedule has changed; reload it.")
    row = current.installments.select_for_update().filter(pk=installment_id).first()
    if row is None:
        raise InstallmentReferenceUnavailable("Current installment not found.")
    existing = PatientInstallmentCancellation.objects.filter(installment=row).first()
    if existing is not None and existing.reason == reason.strip():
        return existing
    remaining = 0 if existing else row.amount_rial - row.paid_amount_rial
    if remaining <= 0:
        raise InstallmentInputInvalid("This installment has no unpaid remainder.")
    result = PatientInstallmentCancellation.objects.create(
        installment=row, cancelled_amount_rial=remaining, reason=reason.strip()
    )
    record_event(
        action="installment_remainder.cancelled",
        module="finance",
        actor=actor,
        object_type="installment",
        object_id=str(row.pk),
        request=request,
        after_data={"cancellation_id": str(result.pk), "released_rial": remaining},
    )
    return result
