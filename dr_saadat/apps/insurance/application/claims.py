"""Transactional application services for insurer claims and receipt allocation."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef
from django.db.models.functions import Floor
from django.utils import timezone

from dr_saadat.apps.identity.application_reception import is_reception
from dr_saadat.apps.insurance.models import (
    InsuranceClaimBatch,
    InsuranceClaimBatchSequence,
    InsuranceClaimLine,
    InsuranceClaimReview,
    InsuranceReceipt,
    InsuranceReceiptAllocation,
    InsuranceReferral,
    Insurer,
)
from dr_saadat.apps.workdays.application.commands import assert_workday_open
from dr_saadat.apps.workforce.application.doctors import get_claim_doctor_labels


class ClaimReferenceUnavailable(Exception):
    """A selected insurer, referral, or claim line is unavailable."""


class ClaimStateConflict(Exception):
    """A claim is not in a state that permits the requested operation."""


class ClaimInputInvalid(Exception):
    """A claim amount or review decision violates the business rules."""


class ClaimDuplicate(Exception):
    """A treatment item or receipt number has already been recorded."""


def _next_batch_number() -> str:
    sequence = InsuranceClaimBatchSequence.objects.select_for_update().filter(pk=1).first()
    if sequence is None:
        try:
            with transaction.atomic():
                sequence = InsuranceClaimBatchSequence.objects.create(pk=1, next_number=1)
        except IntegrityError:
            sequence = InsuranceClaimBatchSequence.objects.select_for_update().get(pk=1)
    number = sequence.next_number
    sequence.next_number += 1
    sequence.save(update_fields=["next_number"])
    return f"IC-{number:08d}"


def _refresh_batch_status(batch: InsuranceClaimBatch) -> None:
    lines = list(batch.lines.all())
    if not lines:
        return
    all_reviewed = all(
        line.approved_amount_rial + line.rejected_amount_rial == line.claimed_amount_rial
        for line in lines
    )
    any_reviewed = any(line.approved_amount_rial or line.rejected_amount_rial for line in lines)
    all_paid = all(line.received_amount_rial == line.approved_amount_rial for line in lines)
    any_paid = any(line.received_amount_rial for line in lines)
    if all_reviewed and all_paid and any_paid:
        batch.status = InsuranceClaimBatch.Status.PAID
    elif any_paid:
        batch.status = InsuranceClaimBatch.Status.PARTIALLY_PAID
    elif all_reviewed:
        batch.status = InsuranceClaimBatch.Status.REVIEWED
    elif any_reviewed:
        batch.status = InsuranceClaimBatch.Status.PARTIALLY_REVIEWED
    else:
        batch.status = InsuranceClaimBatch.Status.SUBMITTED
    batch.save(update_fields=["status"])


def unclaimed_insurance_items() -> Any:
    from dr_saadat.apps.treatments.models import TreatmentItem

    return TreatmentItem.objects.filter(
        status=TreatmentItem.Status.COMPLETED,
        insurance_share__gt=0,
        insurance_share=Floor("insurance_share"),
    ).filter(~Exists(InsuranceClaimLine.objects.filter(treatment_item_id=OuterRef("pk"))))


@transaction.atomic
def create_claim_batch(*, values: dict[str, Any], actor: Any) -> InsuranceClaimBatch:
    from dr_saadat.apps.treatments.models import TreatmentItem

    insurer = Insurer.objects.select_for_update().filter(pk=values["insurer_id"]).first()
    if insurer is None:
        raise ClaimReferenceUnavailable("The selected insurer does not exist.")
    referral_ids = sorted(set(values["referral_ids"]), key=str)
    referrals = list(
        InsuranceReferral.objects.select_for_update()
        .filter(pk__in=referral_ids, insurer=insurer)
        .order_by("pk")
    )
    if len(referrals) != len(referral_ids):
        raise ClaimReferenceUnavailable("Every referral must belong to the selected insurer.")
    if any(not referral.is_sent for referral in referrals):
        raise ClaimStateConflict("Only submitted insurance referrals can be claimed.")

    unclaimed_only = values.get("unclaimed_only", False)
    if unclaimed_only and (is_reception(actor) or not actor.has_perm("insurance.claims.read")):
        raise ClaimStateConflict("The staff member cannot submit from the claim queue.")
    source = unclaimed_insurance_items() if unclaimed_only else TreatmentItem.objects.all()
    items = list(
        source.select_for_update()
        .filter(
            insurance_referral_id__in=referral_ids,
            status=TreatmentItem.Status.COMPLETED,
            insurance_share__gt=0,
        )
        .select_related("session")
        .prefetch_related("tooth_links__tooth")
        .order_by("pk")
    )
    if not items:
        raise ClaimStateConflict(
            "No completed, non-zero insurer-share treatment items are available "
            "for these referrals."
        )
    if unclaimed_only and {item.insurance_referral_id for item in items} != set(referral_ids):
        raise ClaimStateConflict(
            "At least one selected referral has no unclaimed eligible services."
        )
    item_ids = [item.pk for item in items]
    if InsuranceClaimLine.objects.filter(treatment_item_id__in=item_ids).exists():
        raise ClaimDuplicate("One or more treatment items have already been submitted in a claim.")

    referrals_by_id = {referral.pk: referral for referral in referrals}
    batch = InsuranceClaimBatch.objects.create(
        batch_number=_next_batch_number(),
        insurer=insurer,
        status=InsuranceClaimBatch.Status.SUBMITTED,
        submitted_at=timezone.now(),
        sent_on=values.get("sent_on", timezone.localdate()),
        submitted_by=actor,
        created_by=actor,
        note=values.get("note", ""),
    )
    lines = []
    doctors = get_claim_doctor_labels({item.doctor_id for item in items})
    for item in items:
        referral_id = item.insurance_referral_id
        if referral_id is None:
            raise ClaimReferenceUnavailable("A treatment item is missing its insurance referral.")
        amount = Decimal(item.insurance_share)
        if not amount.is_finite() or amount <= 0 or amount != amount.to_integral_value():
            raise ClaimInputInvalid("Insurance claim amounts must be positive whole Rial values.")
        teeth = [
            {
                "fdi_code": link.tooth.fdi_code,
                "surface_code": link.surface_code,
            }
            for link in item.tooth_links.all()
        ]
        # Claim codes come from the historical replacement snapshot, never the
        # insurer's current tariff. Keep the actual treatment identity separately.
        claim_code = item.treatment_code_snapshot
        claim_name = item.treatment_name_snapshot
        claim_price = str(item.treatment_price_snapshot)
        replacement = item.insurance_alternative_tariff_snapshot
        if item.insurance_alternative_tariff_item_id is not None or replacement:
            if not isinstance(replacement, dict) or not replacement.get("code"):
                raise ClaimInputInvalid("The historical replacement tariff code is unavailable.")
            claim_code = replacement["code"]
            claim_name = str(replacement.get("description", claim_code))
            claim_price = str(replacement.get("price_rial", ""))
        lines.append(
            InsuranceClaimLine(
                batch=batch,
                referral=referrals_by_id[referral_id],
                treatment_item_id=item.pk,
                patient_id=item.session.patient_id,
                treatment_date=item.session.session_date,
                service_snapshot={
                    "treatment_name": item.treatment_name_snapshot,
                    "treatment_code": item.treatment_code_snapshot,
                    "claim_service_code": claim_code,
                    "claim_service_name": claim_name,
                    "claim_service_price_rial": claim_price,
                    "treatment_price_rial": str(item.treatment_price_snapshot),
                    "insurance_share_rial": str(item.insurance_share),
                    "patient_share_rial": str(item.patient_share),
                    **doctors.get(item.doctor_id, {}),
                    "insurance_only": item.insurance_only,
                    "teeth": teeth,
                },
                claimed_amount_rial=int(amount),
            )
        )
    try:
        InsuranceClaimLine.objects.bulk_create(lines)
    except IntegrityError as exc:
        raise ClaimDuplicate(
            "A treatment item has already been submitted in another claim."
        ) from exc
    return batch


@transaction.atomic
def review_claim_batch(
    batch_id: UUID, *, decisions: list[dict[str, Any]], actor: Any
) -> InsuranceClaimBatch | None:
    batch = InsuranceClaimBatch.objects.select_for_update().filter(pk=batch_id).first()
    if batch is None:
        return None
    if batch.status in {InsuranceClaimBatch.Status.PAID, InsuranceClaimBatch.Status.PARTIALLY_PAID}:
        raise ClaimStateConflict("A claim batch with allocated receipts cannot be reviewed again.")
    if not decisions:
        raise ClaimInputInvalid("At least one claim line decision is required.")

    decision_ids = [entry["claim_line_id"] for entry in decisions]
    if len(decision_ids) != len(set(decision_ids)):
        raise ClaimInputInvalid("A claim line may appear only once in a review request.")
    lines = {
        line.pk: line
        for line in InsuranceClaimLine.objects.select_for_update()
        .filter(batch=batch, pk__in=decision_ids)
        .order_by("pk")
    }
    if len(lines) != len(decision_ids):
        raise ClaimReferenceUnavailable("One or more claim lines do not belong to this batch.")

    for entry in decisions:
        line = lines[entry["claim_line_id"]]
        if line.approved_amount_rial or line.rejected_amount_rial:
            raise ClaimStateConflict("A claim line can be reviewed only once.")
        approved = entry["approved_amount_rial"]
        rejected = entry["rejected_amount_rial"]
        if approved + rejected != line.claimed_amount_rial:
            raise ClaimInputInvalid(
                "Approved and rejected amounts must add up to the claimed amount."
            )
        reason = entry.get("rejection_reason", "").strip()
        if rejected and not reason:
            raise ClaimInputInvalid("A rejection reason is required for a rejected amount.")
        line.approved_amount_rial = approved
        line.rejected_amount_rial = rejected
        line.status = (
            InsuranceClaimLine.Status.REJECTED
            if approved == 0
            else InsuranceClaimLine.Status.APPROVED
            if rejected == 0
            else InsuranceClaimLine.Status.PARTIALLY_APPROVED
        )
        line.save(
            update_fields=[
                "approved_amount_rial",
                "rejected_amount_rial",
                "status",
            ]
        )
        InsuranceClaimReview.objects.create(
            claim_line=line,
            approved_amount_rial=approved,
            rejected_amount_rial=rejected,
            rejection_reason=reason,
            reviewed_by=actor,
            note=entry.get("note", ""),
        )
    _refresh_batch_status(batch)
    return batch


@transaction.atomic
def record_insurance_receipt(*, values: dict[str, Any], actor: Any) -> InsuranceReceipt:
    assert_workday_open(values["received_date"])
    insurer = Insurer.objects.select_for_update().filter(pk=values["insurer_id"]).first()
    if insurer is None:
        raise ClaimReferenceUnavailable("The selected insurer does not exist.")
    allocations = values["allocations"]
    if not allocations:
        raise ClaimInputInvalid("At least one claim allocation is required.")
    total = sum(entry["amount_rial"] for entry in allocations)
    if total > values["amount_rial"]:
        raise ClaimInputInvalid("Allocated amounts cannot exceed the received amount.")
    line_ids = [entry["claim_line_id"] for entry in allocations]
    if len(line_ids) != len(set(line_ids)):
        raise ClaimInputInvalid("A claim line may appear only once per receipt.")

    lines = {
        line.pk: line
        for line in InsuranceClaimLine.objects.select_for_update()
        .select_related("batch")
        .filter(pk__in=line_ids, batch__insurer=insurer)
        .order_by("pk")
    }
    if len(lines) != len(line_ids):
        raise ClaimReferenceUnavailable("Every claim line must belong to this insurer.")
    for entry in allocations:
        line = lines[entry["claim_line_id"]]
        if line.approved_amount_rial <= 0:
            raise ClaimStateConflict("Receipts can be allocated only to approved claim amounts.")
        if entry["amount_rial"] > line.approved_amount_rial - line.received_amount_rial:
            raise ClaimInputInvalid("An allocation exceeds the approved amount still outstanding.")

    try:
        receipt = InsuranceReceipt.objects.create(
            insurer=insurer,
            receipt_number=values["receipt_number"],
            received_date=values["received_date"],
            amount_rial=values["amount_rial"],
            reference=values.get("reference", ""),
            note=values.get("note", ""),
            recorded_by=actor,
        )
    except IntegrityError as exc:
        raise ClaimDuplicate(
            "This receipt number already exists for the selected insurer."
        ) from exc

    affected_batches: dict[UUID, InsuranceClaimBatch] = {}
    for entry in allocations:
        line = lines[entry["claim_line_id"]]
        InsuranceReceiptAllocation.objects.create(
            receipt=receipt,
            claim_line=line,
            amount_rial=entry["amount_rial"],
            allocated_by=actor,
        )
        line.received_amount_rial += entry["amount_rial"]
        line.status = (
            InsuranceClaimLine.Status.PAID
            if line.received_amount_rial == line.approved_amount_rial
            else InsuranceClaimLine.Status.PARTIALLY_PAID
        )
        line.save(update_fields=["received_amount_rial", "status"])
        affected_batches[line.batch_id] = line.batch
    for batch in affected_batches.values():
        _refresh_batch_status(batch)
    return receipt
