"""Application services for immutable patient installment schedules."""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Sum

from dr_saadat.apps.finance.application.patient_summary import patient_summary
from dr_saadat.apps.finance.models import (
    PatientAccount,
    PatientInstallment,
    PatientInstallmentPayment,
    PatientInstallmentPlan,
    PatientInstallmentPlanRevision,
    PatientLedgerAllocation,
    PatientLedgerEntry,
)


class InstallmentInputInvalid(ValueError):
    """Raised when an installment plan violates a financial invariant."""


class InstallmentReferenceUnavailable(LookupError):
    """Raised when a referenced ledger or installment record is unavailable."""


class InstallmentDuplicateSource(ValueError):
    """Raised when an idempotency source key has already been used."""


def _positive_integer(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise InstallmentInputInvalid(f"{label} must be a positive whole Rial integer.")
    return value


def _require_permission(actor: Any, permission: str) -> None:
    if not getattr(actor, "is_authenticated", False):
        raise PermissionDenied("An authenticated actor is required.")
    if not actor.has_perm(permission):
        raise PermissionDenied(f"Missing permission: {permission}")


def _validate_due_dates(due_dates: list[date], count: int) -> None:
    if not isinstance(due_dates, list) or len(due_dates) != count:
        raise InstallmentInputInvalid("The number of due dates must match the installment count.")
    if any(not isinstance(item, date) or isinstance(item, datetime) for item in due_dates):
        raise InstallmentInputInvalid("Every installment due date must be a calendar date.")
    if any(left >= right for left, right in zip(due_dates, due_dates[1:], strict=False)):
        raise InstallmentInputInvalid("Installment due dates must be strictly increasing.")


def _create_installment_rows(
    *,
    revision: PatientInstallmentPlanRevision,
    principal_rial: int,
    due_dates: list[date],
    carried_paid_rial: int = 0,
) -> list[PatientInstallment]:
    count = revision.installment_count
    base_amount, remainder = divmod(principal_rial, count)
    if base_amount <= 0:
        raise InstallmentInputInvalid(
            "The installment count exceeds the payable principal in Rial."
        )
    rows: list[PatientInstallment] = []
    remaining_carried = carried_paid_rial
    for sequence, due_date in enumerate(due_dates, start=1):
        amount = base_amount + (1 if sequence <= remainder else 0)
        carried = min(amount, remaining_carried)
        remaining_carried -= carried
        rows.append(
            PatientInstallment.objects.create(
                revision=revision,
                sequence=sequence,
                amount_rial=amount,
                due_date=due_date,
                carried_paid_amount_rial=carried,
            )
        )
    if remaining_carried:
        raise InstallmentInputInvalid(
            "The revised schedule cannot contain less than the already-paid amount."
        )
    return rows


@transaction.atomic
def create_installment_plan(
    *,
    obligation_entry_id: UUID,
    installment_count: int,
    due_dates: list[date],
    actor: Any,
    down_payment_rial: int = 0,
    down_payment_allocation_id: UUID | None = None,
    reason: str = "",
    principal_rial: int | None = None,
) -> PatientInstallmentPlan:
    """Create the first schedule revision for an existing patient obligation.

    A non-zero down payment must already exist as a ledger allocation against
    the exact obligation; the plan never creates or duplicates a ledger posting.
    """
    _require_permission(actor, "finance.create_installment_plan")
    count = _positive_integer(installment_count, "Installment count")
    if count > 120:
        raise InstallmentInputInvalid("An installment plan cannot exceed 120 installments.")
    if (
        isinstance(down_payment_rial, bool)
        or not isinstance(down_payment_rial, int)
        or down_payment_rial < 0
    ):
        raise InstallmentInputInvalid("Down payment must be a non-negative whole Rial integer.")
    _validate_due_dates(due_dates, count)

    obligation = (
        PatientLedgerEntry.objects.select_for_update()
        .select_related("account")
        .filter(pk=obligation_entry_id)
        .first()
    )
    if obligation is None:
        raise InstallmentReferenceUnavailable("The patient obligation does not exist.")
    if obligation.entry_type != PatientLedgerEntry.EntryType.OBLIGATION:
        raise InstallmentInputInvalid("An installment plan must reference a patient obligation.")
    if principal_rial is not None:
        _positive_integer(principal_rial, "Installment principal")
        if down_payment_rial or down_payment_allocation_id is not None:
            raise InstallmentInputInvalid("A chosen principal cannot include a down payment.")
        if principal_rial > obligation.amount_rial:
            raise InstallmentInputInvalid("The principal exceeds the selected obligation.")
        if obligation.allocations_as_obligation.exists():
            raise InstallmentInputInvalid("Partially settled obligations require reconciliation.")
        if (
            principal_rial
            > patient_summary(obligation.account.patient_id)["non_installment_debt_rial"]
        ):
            raise InstallmentInputInvalid("Schedule exceeds the patient's unscheduled debt.")
    if down_payment_rial >= obligation.amount_rial:
        raise InstallmentInputInvalid("The down payment must be smaller than the obligation.")

    allocation = None
    if down_payment_rial:
        if down_payment_allocation_id is None:
            raise InstallmentInputInvalid(
                "A non-zero down payment requires a recorded ledger allocation."
            )
        allocation = (
            PatientLedgerAllocation.objects.select_for_update()
            .filter(pk=down_payment_allocation_id)
            .first()
        )
        if allocation is None:
            raise InstallmentReferenceUnavailable("The down-payment allocation does not exist.")
        if (
            allocation.obligation_entry_id != obligation.pk
            or allocation.amount_rial != down_payment_rial
        ):
            raise InstallmentInputInvalid(
                "The down-payment allocation must exactly match this obligation and amount."
            )
    elif down_payment_allocation_id is not None:
        raise InstallmentInputInvalid("A zero down payment cannot reference a payment allocation.")

    if PatientInstallmentPlan.objects.filter(obligation_entry=obligation).exists():
        raise InstallmentInputInvalid("An installment plan already exists for this obligation.")

    plan = PatientInstallmentPlan.objects.create(
        account=obligation.account,
        obligation_entry=obligation,
        principal_rial=principal_rial,
        created_by=actor,
    )
    revision = PatientInstallmentPlanRevision.objects.create(
        plan=plan,
        revision_number=1,
        down_payment_rial=down_payment_rial,
        down_payment_allocation=allocation,
        installment_count=count,
        reason=reason.strip(),
        created_by=actor,
    )
    _create_installment_rows(
        revision=revision,
        principal_rial=principal_rial
        if principal_rial is not None
        else obligation.amount_rial - down_payment_rial,
        due_dates=due_dates,
    )
    return plan


@transaction.atomic
def create_account_installment_plan(
    *,
    account_id: UUID,
    principal_rial: int,
    due_dates: list[date],
    actor: Any,
    creation_key: str,
    reason: str = "",
) -> PatientInstallmentPlan:
    """Reserve net ordinary account debt without posting a new financial event."""
    _require_permission(actor, "finance.create_installment_plan")
    principal = _positive_integer(principal_rial, "Installment principal")
    count = len(due_dates)
    if not 1 <= count <= min(120, principal):
        raise InstallmentInputInvalid("Invalid installment count for the chosen principal.")
    _validate_due_dates(due_dates, count)
    if not isinstance(creation_key, str) or not 1 <= len(creation_key.strip()) <= 128:
        raise InstallmentInputInvalid("A stable creation key is required.")
    key = creation_key.strip()
    account = PatientAccount.objects.select_for_update().filter(pk=account_id).first()
    if account is None:
        raise InstallmentReferenceUnavailable("Patient financial account not found.")
    existing = PatientInstallmentPlan.objects.filter(account=account, creation_key=key).first()
    if existing is not None:
        initial = existing.revisions.filter(revision_number=1).first()
        if (
            existing.obligation_entry_id is None
            and existing.principal_rial == principal
            and initial is not None
            and initial.reason == reason.strip()
            and list(initial.installments.order_by("sequence").values_list("due_date", flat=True))
            == due_dates
        ):
            return existing
        raise InstallmentDuplicateSource("This installment creation key is already in use.")
    if principal > patient_summary(account.patient_id)["non_installment_debt_rial"]:
        raise InstallmentInputInvalid("Schedule exceeds the patient's unscheduled debt.")
    plan = PatientInstallmentPlan.objects.create(
        account=account,
        principal_rial=principal,
        creation_key=key,
        created_by=actor,
    )
    revision = PatientInstallmentPlanRevision.objects.create(
        plan=plan,
        revision_number=1,
        installment_count=count,
        reason=reason.strip(),
        created_by=actor,
    )
    _create_installment_rows(revision=revision, principal_rial=principal, due_dates=due_dates)
    return plan


@transaction.atomic
def revise_installment_plan(
    *,
    plan_id: UUID,
    installment_count: int,
    due_dates: list[date],
    reason: str,
    actor: Any,
) -> PatientInstallmentPlanRevision:
    """Append a new schedule revision while preserving paid amounts and history."""
    _require_permission(actor, "finance.revise_installment_plan")
    count = _positive_integer(installment_count, "Installment count")
    if count > 120:
        raise InstallmentInputInvalid("An installment plan cannot exceed 120 installments.")
    if not isinstance(reason, str) or not reason.strip() or len(reason.strip()) > 500:
        raise InstallmentInputInvalid("A revision reason between 1 and 500 characters is required.")
    _validate_due_dates(due_dates, count)

    plan = PatientInstallmentPlan.objects.select_for_update().filter(pk=plan_id).first()
    if plan is None:
        raise InstallmentReferenceUnavailable("The installment plan does not exist.")
    latest = plan.revisions.order_by("-revision_number").first()
    if latest is None:
        raise InstallmentReferenceUnavailable("The installment plan has no valid revision.")
    previous_installments = list(
        PatientInstallment.objects.filter(revision=latest).prefetch_related(
            "payments", "cancellation"
        )
    )
    if any(item.cancelled_amount_rial for item in previous_installments):
        raise InstallmentInputInvalid("A plan with cancelled installments cannot be rescheduled.")
    paid_total = sum(
        item.carried_paid_amount_rial + sum(payment.amount_rial for payment in item.payments.all())
        for item in previous_installments
    )
    if plan.principal_rial is not None:
        principal = plan.principal_rial
    else:
        obligation_id = plan.obligation_entry_id
        if obligation_id is None:
            raise InstallmentReferenceUnavailable("The installment plan has no valid obligation.")
        obligation = PatientLedgerEntry.objects.select_for_update().get(pk=obligation_id)
        principal = obligation.amount_rial - latest.down_payment_rial
    if paid_total > principal:
        raise InstallmentInputInvalid("Recorded installment payments exceed the revised principal.")

    revision = PatientInstallmentPlanRevision.objects.create(
        plan=plan,
        revision_number=latest.revision_number + 1,
        down_payment_rial=latest.down_payment_rial,
        down_payment_allocation=latest.down_payment_allocation,
        installment_count=count,
        reason=reason.strip(),
        created_by=actor,
    )
    _create_installment_rows(
        revision=revision,
        principal_rial=principal,
        due_dates=due_dates,
        carried_paid_rial=paid_total,
    )
    return revision


@transaction.atomic
def allocate_installment_payment(
    *,
    installment_id: UUID,
    ledger_allocation_id: UUID,
    amount_rial: int,
    actor: Any,
    source_key: str = "",
) -> PatientInstallmentPayment:
    """Map an existing ledger allocation to an installment without a second posting."""
    _require_permission(actor, "finance.allocate_installment_payment")
    amount = _positive_integer(amount_rial, "Installment payment")
    if source_key and PatientInstallmentPayment.objects.filter(source_key=source_key).exists():
        raise InstallmentDuplicateSource(
            "This installment payment source has already been recorded."
        )

    installment_ref = (
        PatientInstallment.objects.filter(pk=installment_id).values("revision__plan_id").first()
    )
    if installment_ref is None:
        raise InstallmentReferenceUnavailable("The installment does not exist.")

    # Serialize payment allocation with schedule revisions. Keep the lock order
    # identical to the database trigger: plan, installment, then ledger allocation.
    plan = (
        PatientInstallmentPlan.objects.select_for_update()
        .filter(pk=installment_ref["revision__plan_id"])
        .first()
    )
    if plan is None:
        raise InstallmentReferenceUnavailable("The installment plan does not exist.")

    installment = (
        PatientInstallment.objects.select_for_update()
        .select_related("revision")
        .filter(pk=installment_id)
        .first()
    )
    allocation = (
        PatientLedgerAllocation.objects.select_for_update().filter(pk=ledger_allocation_id).first()
    )
    if installment is None or allocation is None:
        raise InstallmentReferenceUnavailable(
            "The installment or ledger allocation does not exist."
        )
    latest_revision_id = (
        plan.revisions.order_by("-revision_number").values_list("pk", flat=True).first()
    )
    if installment.revision_id != latest_revision_id:
        raise InstallmentInputInvalid(
            "Installment payments can only be allocated to the current plan revision."
        )
    if plan.obligation_entry_id is not None:
        if allocation.obligation_entry_id != plan.obligation_entry_id:
            raise InstallmentInputInvalid(
                "The ledger allocation belongs to a different obligation."
            )
    elif (
        allocation.obligation_entry.account_id != plan.account_id
        or allocation.credit_entry.account_id != plan.account_id
        or allocation.credit_entry.created_at < plan.created_at
    ):
        raise InstallmentInputInvalid(
            "Account plan allocation must use a new credit in the same account."
        )
    if plan.revisions.filter(down_payment_allocation=allocation).exists():
        raise InstallmentInputInvalid("The down-payment allocation cannot also pay an installment.")

    allocated_to_installments = (
        PatientInstallmentPayment.objects.filter(ledger_allocation=allocation).aggregate(
            total=Sum("amount_rial")
        )["total"]
        or 0
    )
    if amount > allocation.amount_rial - allocated_to_installments:
        raise InstallmentInputInvalid(
            "The installment mapping exceeds the unassigned ledger allocation."
        )

    if amount > installment.remaining_amount_rial:
        raise InstallmentInputInvalid("The payment exceeds the installment's remaining amount.")

    try:
        return PatientInstallmentPayment.objects.create(
            installment=installment,
            ledger_allocation=allocation,
            amount_rial=amount,
            source_key=source_key,
            allocated_by=actor,
        )
    except IntegrityError as exc:
        if source_key:
            raise InstallmentDuplicateSource(
                "This installment payment source has already been recorded."
            ) from exc
        raise
