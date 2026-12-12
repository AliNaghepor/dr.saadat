"""Doctor commission rates, accruals, staged settlement and reversal services."""

from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID, uuid4

from django.db import IntegrityError, transaction
from django.db.models import Q, Sum

from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.finance.application.cashbox import (
    CashboxDuplicateSource,
    CashboxInputInvalid,
    CashboxReferenceUnavailable,
    record_staff_payroll_expense,
    reverse_clinic_expense,
)
from dr_saadat.apps.insurance.models import InsuranceReceiptAllocation
from dr_saadat.apps.patients.domain.jalali import jalali_to_gregorian
from dr_saadat.apps.treatments.models import TreatmentItem
from dr_saadat.apps.workforce.models import (
    Doctor,
    DoctorCommissionAccrual,
    DoctorCommissionPayment,
    DoctorCommissionPaymentAllocation,
    DoctorCommissionRate,
)

MAX_RIAL = 9_223_372_036_854_775_807


def _period(value: str) -> str:
    """New commission writes require an explicitly Jalali period."""
    if not isinstance(value, str) or not re.fullmatch(r"J\d{4}-(0[1-9]|1[0-2])", value):
        raise ValueError("New commission periods must use JYYYY-MM (Jalali).")
    year = int(value[1:5])
    if not 1200 <= year < 1600:
        raise ValueError("Unsupported Jalali commission year.")
    return value


def _rial(value: Any, *, allow_zero: bool = False) -> int:
    if isinstance(value, bool):
        raise ValueError("Amounts must be whole Rial integers.")
    try:
        if isinstance(value, Decimal):
            if value != value.to_integral_value():
                raise ValueError
            amount = int(value)
        else:
            amount = int(value)
            if str(amount) != str(value).strip():
                raise ValueError
    except (TypeError, ValueError) as exc:
        raise ValueError("Amounts must be whole Rial integers.") from exc
    if amount < (0 if allow_zero else 1) or amount > MAX_RIAL:
        raise ValueError("Amounts must be whole Rial integers within the supported range.")
    return amount


def _commission(basis: int, rate: Decimal) -> int:
    return int(
        (Decimal(basis) * rate / Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    )


def _month_bounds(key: str) -> tuple[date, date]:
    year, month = (int(part) for part in _period(key)[1:].split("-"))
    start = jalali_to_gregorian(year, month, 1)
    next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
    end = jalali_to_gregorian(next_year, next_month, 1) - timedelta(days=1)
    return start, end


def _quarter_start(key: str) -> str:
    year, month = (int(part) for part in _period(key)[1:].split("-"))
    first = ((month - 1) // 3) * 3 + 1
    return f"J{year:04d}-{first:02d}"


def _next_quarter_start(key: str) -> date:
    year, month = (int(part) for part in _quarter_start(key)[1:].split("-"))
    return (
        jalali_to_gregorian(year + 1, 1, 1)
        if month == 10
        else jalali_to_gregorian(year, month + 3, 1)
    )


def _require_reconciled_history(doctor_ids: list[UUID]) -> None:
    # Old accruals used Gregorian periods and different bucket semantics.
    # Do not silently duplicate, rewrite or settle them under the new policy.
    if (
        DoctorCommissionAccrual.objects.filter(doctor_id__in=doctor_ids)
        .exclude(period_key__startswith="J")
        .exists()
        or DoctorCommissionPayment.objects.filter(doctor_id__in=doctor_ids)
        .exclude(period_key__startswith="J")
        .exists()
    ):
        raise Conflict("Legacy commission history requires reconciliation before new settlement.")


@transaction.atomic
def create_doctor_commission_rate(
    *,
    actor: Any,
    doctor_id: UUID,
    effective_from: date,
    effective_to: date | None,
    free_rate: Any,
    franchise_rate: Any,
    insurance_rate: Any,
    insurance_basis: str,
    free_payout_cadence: str,
    franchise_payout_cadence: str,
    insurance_payout_cadence: str,
) -> DoctorCommissionRate:
    if effective_to is not None and effective_to < effective_from:
        raise ValueError("effective_to cannot precede effective_from.")
    rates: list[Decimal] = []
    for value in (free_rate, franchise_rate, insurance_rate):
        try:
            rate = Decimal(str(value))
        except Exception as exc:
            raise ValueError("Commission rates must be decimal percentages.") from exc
        exponent = rate.as_tuple().exponent
        if (
            not rate.is_finite()
            or rate < 0
            or rate > 100
            or not isinstance(exponent, int)
            or exponent < -2
        ):
            raise ValueError("Commission rates must be between 0 and 100 with at most 2 decimals.")
        rates.append(rate)
    if insurance_basis not in DoctorCommissionRate.InsuranceBasis.values:
        raise ValueError("Unsupported insurance commission basis.")
    cadences = (free_payout_cadence, franchise_payout_cadence, insurance_payout_cadence)
    if any(value not in DoctorCommissionRate.Cadence.values for value in cadences):
        raise ValueError("Unsupported commission payout cadence.")
    doctor = Doctor.objects.select_for_update().filter(pk=doctor_id, is_active=True).first()
    if doctor is None:
        raise ValueError("An active doctor profile is required.")
    try:
        return DoctorCommissionRate.objects.create(
            doctor=doctor,
            effective_from=effective_from,
            effective_to=effective_to,
            free_rate=rates[0],
            franchise_rate=rates[1],
            insurance_rate=rates[2],
            insurance_basis=insurance_basis,
            free_payout_cadence=free_payout_cadence,
            franchise_payout_cadence=franchise_payout_cadence,
            insurance_payout_cadence=insurance_payout_cadence,
            created_by=actor,
        )
    except IntegrityError as exc:
        raise Conflict("The doctor commission rate overlaps an existing effective period.") from exc


@transaction.atomic
def generate_doctor_commission_accruals(
    *, actor: Any, period_key: str, doctor_id: UUID | None = None
) -> dict[str, Any]:
    key = _period(period_key)
    start, end = _month_bounds(key)
    treatments = (
        TreatmentItem.objects.select_related("session")
        .filter(
            status=TreatmentItem.Status.COMPLETED,
            session__session_date__lte=end,
            insurance_only=False,
        )
        .order_by("doctor_id", "pk")
    )
    if doctor_id is not None:
        treatments = treatments.filter(doctor_id=doctor_id)

    # Serialize generation, rate changes and payment for each affected doctor.
    doctor_scope = Doctor.objects.filter(pk__in=treatments.order_by().values("doctor_id"))
    if doctor_id is not None:
        doctor_scope = Doctor.objects.filter(pk=doctor_id)
    locked_doctors = list(
        doctor_scope.order_by("pk").select_for_update().values_list("pk", flat=True)
    )
    if doctor_id is not None and not locked_doctors:
        raise ValueError("Doctor not found.")
    _require_reconciled_history(locked_doctors)
    treatments = treatments.filter(doctor_id__in=locked_doctors)

    inserted = 0
    skipped = 0
    missing_rate_count = 0
    totals = {"free": 0, "franchise": 0, "insurance": 0}
    for item in treatments:
        rate = (
            DoctorCommissionRate.objects.filter(
                doctor_id=item.doctor_id,
                effective_from__lte=item.session.session_date,
            )
            .filter(models_q_rate_end(item.session.session_date))
            .order_by("-effective_from")
            .first()
        )
        if rate is None:
            if start <= item.session.session_date <= end:
                missing_rate_count += 1
            continue
        patient_share = Decimal(item.patient_share)
        insurance_share = Decimal(item.insurance_share)
        candidates: list[tuple[str, int, Decimal, str, str]] = []
        in_service_period = start <= item.session.session_date <= end
        insured = bool(
            item.insurance_referral_id or item.insurance_letter_id or insurance_share > 0
        )
        # Patient share is already net of the recorded treatment discount.
        # Fully discounted services have no positive patient commission base.
        if in_service_period and patient_share > 0:
            candidates.append(
                (
                    "franchise" if insured else "free",
                    _rial(patient_share),
                    rate.franchise_rate if insured else rate.free_rate,
                    rate.franchise_payout_cadence if insured else rate.free_payout_cadence,
                    f"treatment:{item.pk}:patient-share",
                )
            )
        if insurance_share > 0:
            if rate.insurance_basis == DoctorCommissionRate.InsuranceBasis.PERFORMED_VALUE:
                if in_service_period:
                    candidates.append(
                        (
                            "insurance",
                            _rial(insurance_share),
                            rate.insurance_rate,
                            rate.insurance_payout_cadence,
                            f"treatment:{item.pk}:performed-insurance",
                        )
                    )
            elif rate.insurance_basis == DoctorCommissionRate.InsuranceBasis.INSURER_RECEIVED:
                allocations = (
                    InsuranceReceiptAllocation.objects.select_related("receipt")
                    .filter(
                        claim_line__treatment_item_id=item.pk,
                        receipt__received_date__range=(start, end),
                    )
                    .order_by("receipt__received_date", "pk")
                )
                for allocation in allocations:
                    candidates.append(
                        (
                            "insurance",
                            allocation.amount_rial,
                            rate.insurance_rate,
                            rate.insurance_payout_cadence,
                            f"receipt-allocation:{allocation.pk}",
                        )
                    )
            else:
                raise Conflict("Unsupported insurance commission basis for this clinic ledger.")

        for bucket, basis, applied_rate, cadence, source_ref in candidates:
            source_version = f"commission-v2:{source_ref}"
            calculated = _commission(basis, applied_rate)
            accrual, created = DoctorCommissionAccrual.objects.get_or_create(
                doctor_id=item.doctor_id,
                bucket=bucket,
                period_key=key,
                source_version=source_version,
                defaults={
                    "treatment_item_id": item.pk,
                    "basis_amount_rial": basis,
                    "applied_rate": applied_rate,
                    "calculated_amount_rial": calculated,
                    "payout_cadence": cadence,
                    "source_snapshot": {
                        "calendar": "jalali",
                        "calculation_policy": "commission-v2",
                        "treatment_name": item.treatment_name_snapshot,
                        "treatment_date": item.session.session_date.isoformat(),
                        "rate_id": str(rate.pk),
                        "insurance_basis": rate.insurance_basis if bucket == "insurance" else None,
                        "source_ref": source_ref,
                    },
                },
            )
            if created:
                inserted += 1
                totals[bucket] += accrual.calculated_amount_rial
            else:
                skipped += 1
    return {
        "period_key": key,
        "inserted_count": inserted,
        "already_generated_count": skipped,
        "missing_rate_count": missing_rate_count,
        "totals_rial": totals,
    }


def models_q_rate_end(on_date: date) -> Q:
    return Q(effective_to__isnull=True) | Q(effective_to__gte=on_date)


def _accrual_paid(accrual: DoctorCommissionAccrual) -> int:
    normal = (
        DoctorCommissionPaymentAllocation.objects.filter(
            accrual=accrual, reverses_allocation__isnull=True
        ).aggregate(total=Sum("amount_rial"))["total"]
        or 0
    )
    reversed_total = (
        DoctorCommissionPaymentAllocation.objects.filter(
            reverses_allocation__accrual=accrual
        ).aggregate(total=Sum("amount_rial"))["total"]
        or 0
    )
    return normal - reversed_total


@transaction.atomic
def record_doctor_commission_payment(
    *,
    actor: Any,
    doctor_id: UUID,
    period_key: str,
    payment_date: date,
    amount_rial: Any,
    payment_method: str,
    allocation_items: list[dict[str, Any]],
    tracking_reference: str = "",
    payment_channel_id: UUID | None = None,
    request_id: UUID | None = None,
) -> tuple[DoctorCommissionPayment, int]:
    key = _period(period_key)
    amount = _rial(amount_rial)
    if payment_method not in DoctorCommissionPayment.Method.values:
        raise ValueError("Unsupported payment method.")
    reference = tracking_reference.strip()
    if len(reference) > 120:
        raise ValueError("tracking_reference cannot exceed 120 characters.")
    if not isinstance(allocation_items, list) or not allocation_items:
        raise ValueError("At least one commission allocation is required.")
    if len(allocation_items) > 100:
        raise ValueError("At most 100 commission allocations are allowed.")
    doctor = Doctor.objects.select_for_update().filter(pk=doctor_id, is_active=True).first()
    if doctor is None:
        raise ValueError("An active doctor profile is required.")
    _require_reconciled_history([doctor.pk])
    payment_id = request_id or uuid4()
    if DoctorCommissionPayment.objects.filter(pk=payment_id).exists():
        raise Conflict("Commission request already recorded; refresh payment history.")
    normalized: list[tuple[DoctorCommissionAccrual, int]] = []
    seen: set[UUID] = set()
    total = 0
    buckets: set[str] = set()
    cadences: set[str] = set()
    for entry in allocation_items:
        if not isinstance(entry, dict) or set(entry) != {"accrual_id", "amount_rial"}:
            raise ValueError("Each allocation must contain accrual_id and amount_rial only.")
        accrual_id = UUID(str(entry["accrual_id"]))
        if accrual_id in seen:
            raise ValueError("An accrual can only appear once per payment.")
        seen.add(accrual_id)
        accrual = (
            DoctorCommissionAccrual.objects.select_for_update()
            .filter(pk=accrual_id, doctor=doctor)
            .first()
        )
        if accrual is None:
            raise ValueError("A commission accrual does not belong to this doctor.")
        _period(accrual.period_key)
        allocation_amount = _rial(entry["amount_rial"])
        if _accrual_paid(accrual) + allocation_amount > accrual.calculated_amount_rial:
            raise Conflict("A commission allocation exceeds its outstanding balance.")
        buckets.add(accrual.bucket)
        cadences.add(accrual.payout_cadence)
        if accrual.payout_cadence == DoctorCommissionRate.Cadence.MONTHLY:
            if accrual.period_key != key:
                raise Conflict("Monthly commission allocations must match the payment period.")
            if payment_date < _month_bounds(key)[1] + timedelta(days=1):
                raise Conflict("Monthly commission is payable after the month has closed.")
        if accrual.payout_cadence == DoctorCommissionRate.Cadence.QUARTERLY:
            if _quarter_start(accrual.period_key) != key or _quarter_start(key) != key:
                raise Conflict(
                    "Quarterly commission allocations must use the quarter start period."
                )
            if payment_date < _next_quarter_start(key):
                raise Conflict("Quarterly commission is payable after the quarter has closed.")
        if (
            accrual.payout_cadence == DoctorCommissionRate.Cadence.MANUAL
            and accrual.period_key != key
        ):
            raise Conflict("Manual commission allocations must match their accrual period.")
        normalized.append((accrual, allocation_amount))
        total += allocation_amount
    if len(buckets) != 1 or len(cadences) != 1:
        raise Conflict("A commission payment must contain one bucket and one payout cadence.")
    if total != amount:
        raise ValueError("The sum of allocations must equal amount_rial.")
    if DoctorCommissionPayment.objects.filter(
        doctor=doctor,
        reverses_payment__isnull=True,
        period_key__gt=key,
        allocations__bucket=next(iter(buckets)),
    ).exists():
        raise Conflict("An earlier commission period cannot be paid after a later period.")
    try:
        expense, _movement = record_staff_payroll_expense(
            expense_date=payment_date,
            amount_rial=amount,
            payment_method=payment_method,
            actor=actor,
            source_key=f"doctor-commission-payment:{payment_id}",
            payee=f"Dr. {doctor.first_name} {doctor.last_name}".strip(),
            payment_channel_id=payment_channel_id,
            payment_reference=reference,
            expense_category="Doctor commission",
            expense_description="Doctor commission settlement",
        )
    except CashboxDuplicateSource as exc:
        raise Conflict(str(exc)) from exc
    except (CashboxInputInvalid, CashboxReferenceUnavailable) as exc:
        raise ValueError(str(exc)) from exc
    payment = DoctorCommissionPayment.objects.create(
        pk=payment_id,
        doctor=doctor,
        doctor_name_snapshot=f"{doctor.first_name} {doctor.last_name}".strip(),
        period_key=key,
        payment_date=payment_date,
        amount_rial=amount,
        payment_method=payment_method,
        tracking_reference=reference,
        expense=expense,
        created_by=actor,
    )
    for accrual, allocation_amount in normalized:
        DoctorCommissionPaymentAllocation.objects.create(
            payment=payment,
            accrual=accrual,
            bucket=accrual.bucket,
            amount_rial=allocation_amount,
        )
    remaining = sum(
        item.calculated_amount_rial - _accrual_paid(item) for item, _amount in normalized
    )
    return payment, remaining


@transaction.atomic
def reverse_doctor_commission_payment(
    *,
    actor: Any,
    payment_id: UUID,
    reversal_date: date,
    amount_rial: Any,
    reason: str,
    allocation_items: list[dict[str, Any]],
    request_id: UUID | None = None,
) -> DoctorCommissionPayment:
    amount = _rial(amount_rial)
    reason = reason.strip()
    if not 3 <= len(reason) <= 500:
        raise ValueError("A reversal reason between 3 and 500 characters is required.")
    original = (
        DoctorCommissionPayment.objects.select_for_update(of=("self",))
        .select_related("doctor", "expense")
        .filter(pk=payment_id, reverses_payment__isnull=True)
        .first()
    )
    if original is None:
        raise ValueError("Original commission payment not found.")
    reversal_id = request_id or uuid4()
    if DoctorCommissionPayment.objects.filter(pk=reversal_id).exists():
        raise Conflict("Commission request already recorded; refresh payment history.")
    if reversal_date < original.payment_date:
        raise ValueError("A reversal date cannot precede the original payment.")
    if original.expense_id is None:
        raise Conflict("The original commission payment has no linked expense to reverse.")
    if (
        not isinstance(allocation_items, list)
        or not allocation_items
        or len(allocation_items) > 100
    ):
        raise ValueError("At least one reversal allocation is required.")
    normalized: list[tuple[DoctorCommissionPaymentAllocation, int]] = []
    total = 0
    seen: set[UUID] = set()
    for entry in allocation_items:
        if not isinstance(entry, dict) or set(entry) != {"allocation_id", "amount_rial"}:
            raise ValueError(
                "Each reversal allocation must contain allocation_id and amount_rial only."
            )
        allocation_id = UUID(str(entry["allocation_id"]))
        if allocation_id in seen:
            raise ValueError("An allocation can only be reversed once per request.")
        seen.add(allocation_id)
        allocation = (
            DoctorCommissionPaymentAllocation.objects.select_for_update()
            .filter(pk=allocation_id, payment=original, reverses_allocation__isnull=True)
            .first()
        )
        if allocation is None:
            raise ValueError("A reversal allocation must reference an original allocation.")
        reverse_amount = _rial(entry["amount_rial"])
        already_reversed = (
            allocation.reversal_allocations.aggregate(total=Sum("amount_rial"))["total"] or 0
        )
        if already_reversed + reverse_amount > allocation.amount_rial:
            raise Conflict("A reversal exceeds the allocation's unreversed amount.")
        normalized.append((allocation, reverse_amount))
        total += reverse_amount
    if total != amount:
        raise ValueError("The sum of reversal allocations must equal amount_rial.")
    reversal_expense, _movement = reverse_clinic_expense(
        expense_id=original.expense_id,
        reversal_date=reversal_date,
        amount_rial=amount,
        reason=reason,
        actor=actor,
        source_key=f"doctor-commission-reversal:{reversal_id}",
        commission_reversal=True,
    )
    reversal = DoctorCommissionPayment.objects.create(
        pk=reversal_id,
        doctor=original.doctor,
        doctor_name_snapshot=original.doctor_name_snapshot,
        period_key=original.period_key,
        payment_date=reversal_date,
        amount_rial=amount,
        payment_method=original.payment_method,
        tracking_reference=original.tracking_reference,
        expense=None,
        expense_reversal=reversal_expense,
        reversal_reason=reason,
        reverses_payment=original,
        created_by=actor,
    )
    for allocation, reverse_amount in normalized:
        DoctorCommissionPaymentAllocation.objects.create(
            payment=reversal,
            accrual=None,
            bucket=allocation.bucket,
            amount_rial=reverse_amount,
            reverses_allocation=allocation,
        )
    return reversal
