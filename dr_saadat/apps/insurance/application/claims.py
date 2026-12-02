"""Transactional claim-batch and insurer-review use cases."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.insurance.models import (
    InsuranceClaim,
    InsuranceClaimBatch,
    InsuranceClaimReview,
    InsuranceReferral,
    Insurer,
)
from dr_saadat.apps.patients.application.references import lock_patient
from dr_saadat.apps.treatments.application.claimable_items import (
    ClaimableTreatmentSnapshot,
    get_treatment_item_claim_references,
    lock_treatment_items_for_claim,
    lock_treatment_sessions_for_claim,
)


class InsuranceClaimReferenceUnavailable(Exception):
    """An insurer, referral, or treatment item is not eligible for this claim."""


class InsuranceClaimConflict(Exception):
    """The claim or review conflicts with an existing immutable financial fact."""


def claim_batch_snapshot(batch: InsuranceClaimBatch) -> dict[str, Any]:
    return {
        "id": str(batch.pk),
        "insurer_id": str(batch.insurer_id),
        "batch_number": batch.batch_number,
        "submitted_on": batch.submitted_on.isoformat(),
        "claim_count": batch.claims.count(),
        "created_by_id": batch.created_by_id,
    }


def claim_snapshot(claim: InsuranceClaim) -> dict[str, Any]:
    return {
        "id": str(claim.pk),
        "batch_id": str(claim.batch_id),
        "treatment_item_id": str(claim.treatment_item_id),
        "referral_id": str(claim.referral_id),
        "claimed_amount_rial": str(claim.claimed_amount_rial),
        "accepted_amount_rial": str(claim.accepted_amount_rial),
        "rejected_amount_rial": str(claim.rejected_amount_rial),
        "status": claim.status,
    }


def _fingerprint(
    *,
    insurer_id: UUID,
    submitted_on: date,
    treatment_item_ids: list[UUID],
    notes: str,
) -> str:
    payload = {
        "insurer_id": str(insurer_id),
        "submitted_on": submitted_on.isoformat(),
        "treatment_item_ids": sorted(str(value) for value in treatment_item_ids),
        "notes": notes.strip(),
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _validate_treatment(
    item: ClaimableTreatmentSnapshot,
    *,
    insurer_id: UUID,
    submitted_on: date,
) -> None:
    if item.status != "completed":
        raise InsuranceClaimReferenceUnavailable(
            "Every treatment item must be completed before it can be claimed."
        )
    if item.insurance_share_rial <= Decimal("0"):
        raise InsuranceClaimReferenceUnavailable(
            "Every treatment item must have a positive insurer share."
        )
    tariff_insurer_id = item.insurance_service_snapshot.get("insurer_id")
    if tariff_insurer_id is not None and tariff_insurer_id != str(insurer_id):
        raise InsuranceClaimReferenceUnavailable(
            "The selected insurer tariff service belongs to another insurer."
        )
    if (
        item.referral_id is None
        or item.referral_insurer_id != insurer_id
        or item.referral_patient_id != item.patient_id
    ):
        raise InsuranceClaimReferenceUnavailable(
            "Every treatment item must have a referral for the same patient and insurer."
        )
    if item.referral_sent_at is None:
        raise InsuranceClaimReferenceUnavailable(
            "The referral must be submitted before its treatment can be claimed."
        )
    if item.referral_expires_at is not None and item.referral_expires_at < item.session_date:
        raise InsuranceClaimReferenceUnavailable(
            "The referral was not valid on the treatment date."
        )
    if item.session_date > submitted_on:
        raise InsuranceClaimReferenceUnavailable(
            "A treatment cannot be included before its treatment date."
        )
    if timezone.localdate(item.referral_sent_at) > submitted_on:
        raise InsuranceClaimReferenceUnavailable(
            "The referral must be submitted no later than the claim batch date."
        )


@transaction.atomic
def create_claim_batch(
    *,
    insurer_id: UUID,
    submitted_on: date,
    treatment_item_ids: list[UUID],
    idempotency_key: UUID,
    notes: str,
    actor: Any,
    request: Any = None,
) -> tuple[InsuranceClaimBatch, bool]:
    if not treatment_item_ids:
        raise InsuranceClaimReferenceUnavailable("A claim batch must contain at least one item.")
    if len(treatment_item_ids) != len(set(treatment_item_ids)):
        raise InsuranceClaimReferenceUnavailable("Treatment item IDs must not be repeated.")

    fingerprint = _fingerprint(
        insurer_id=insurer_id,
        submitted_on=submitted_on,
        treatment_item_ids=treatment_item_ids,
        notes=notes,
    )

    existing = InsuranceClaimBatch.objects.filter(
        insurer_id=insurer_id,
        idempotency_key=idempotency_key,
    ).first()
    if existing is not None:
        if existing.request_fingerprint != fingerprint:
            raise InsuranceClaimConflict(
                "This idempotency key was already used with a different claim-batch payload."
            )
        return existing, False

    references = get_treatment_item_claim_references(treatment_item_ids)
    if len(references) != len(treatment_item_ids):
        raise InsuranceClaimReferenceUnavailable(
            "One or more treatment items do not exist or are unavailable."
        )

    # Patient locks precede insurer locks, matching referral creation's lock order.
    patient_ids = sorted({reference.patient_id for reference in references.values()}, key=str)
    for patient_id in patient_ids:
        if not lock_patient(patient_id):
            raise InsuranceClaimReferenceUnavailable(
                "A treatment item's patient record is unavailable."
            )

    insurer = Insurer.objects.select_for_update().filter(pk=insurer_id, is_active=True).first()
    if insurer is None:
        raise InsuranceClaimReferenceUnavailable(
            "The selected insurer does not exist or is inactive."
        )

    # Recheck after acquiring the insurer lock to make concurrent idempotent retries safe.
    existing = InsuranceClaimBatch.objects.filter(
        insurer=insurer,
        idempotency_key=idempotency_key,
    ).first()
    if existing is not None:
        if existing.request_fingerprint != fingerprint:
            raise InsuranceClaimConflict(
                "This idempotency key was already used with a different claim-batch payload."
            )
        return existing, False

    session_ids = {reference.session_id for reference in references.values()}
    if lock_treatment_sessions_for_claim(session_ids) != session_ids:
        raise InsuranceClaimReferenceUnavailable(
            "One or more treatment sessions are unavailable."
        )

    referral_ids = {
        reference.referral_id
        for reference in references.values()
        if reference.referral_id is not None
    }
    referrals = {
        referral.pk: referral
        for referral in InsuranceReferral.objects.select_for_update()
        .filter(pk__in=referral_ids)
        .order_by("pk")
    }
    if len(referrals) != len(referral_ids):
        raise InsuranceClaimReferenceUnavailable(
            "One or more insurance referrals are unavailable."
        )

    snapshots = lock_treatment_items_for_claim(treatment_item_ids)
    if len(snapshots) != len(treatment_item_ids):
        raise InsuranceClaimReferenceUnavailable(
            "One or more treatment items changed or became unavailable."
        )
    for item in snapshots.values():
        reference = references[item.treatment_item_id]
        if (
            item.patient_id != reference.patient_id
            or item.treatment_session_id != reference.session_id
            or item.referral_id != reference.referral_id
        ):
            raise InsuranceClaimConflict(
                "A treatment item's patient, session, or referral changed during claim creation."
            )
        _validate_treatment(
            item, insurer_id=insurer.pk, submitted_on=submitted_on
        )
        if item.referral_id is not None:
            referral = referrals[item.referral_id]
            if referral.patient_id != item.patient_id or referral.insurer_id != insurer.pk:
                raise InsuranceClaimReferenceUnavailable(
                    "The treatment item and referral patient/insurer do not match."
                )

    # The insurer row lock serializes this count-based sequence; batches are never deleted.
    next_number = InsuranceClaimBatch.objects.filter(insurer=insurer).count() + 1
    batch_number = f"CLM-{next_number:06d}"

    try:
        batch = InsuranceClaimBatch.objects.create(
            insurer=insurer,
            batch_number=batch_number,
            submitted_on=submitted_on,
            idempotency_key=idempotency_key,
            request_fingerprint=fingerprint,
            notes=notes.strip(),
            created_by=actor,
        )
        claims = []
        for item in snapshots.values():
            if item.referral_id is None:
                raise InsuranceClaimReferenceUnavailable(
                    "A treatment item has no insurance referral."
                )
            claims.append(
                InsuranceClaim(
                    batch=batch,
                    treatment_item_id=item.treatment_item_id,
                    treatment_session_id=item.treatment_session_id,
                    patient_id=item.patient_id,
                    session_number=item.session_number,
                    session_date=item.session_date,
                    tooth_details_snapshot=item.tooth_details,
                    insurance_service_snapshot=item.insurance_service_snapshot,
                    referral_id=item.referral_id,
                    referral_number_snapshot=item.referral_number,
                    treatment_code_snapshot=item.treatment_code,
                    treatment_name_snapshot=item.treatment_name,
                    treatment_price_snapshot=item.treatment_price_rial,
                    insurance_only=item.insurance_only,
                    # The claim is exactly the insurer share. Mode-D waiver is never included.
                    claimed_amount_rial=item.insurance_share_rial,
                )
            )
        InsuranceClaim.objects.bulk_create(claims)
    except IntegrityError as exc:
        raise InsuranceClaimConflict(
            "A treatment item has already been claimed or the batch identifier conflicts."
        ) from exc

    record_event(
        actor=actor,
        action="insurance.claim_batch.created",
        module="insurance",
        object_type="insurance_claim_batch",
        object_id=str(batch.pk),
        after_data=claim_batch_snapshot(batch),
        request=request,
    )
    return batch, True


@transaction.atomic
def review_claim(
    claim_id: UUID,
    *,
    accepted_amount_rial: Decimal,
    rejected_amount_rial: Decimal,
    reason: str,
    actor: Any,
    request: Any = None,
) -> tuple[InsuranceClaim, InsuranceClaimReview]:
    claim = (
        InsuranceClaim.objects.select_for_update()
        .select_related("batch")
        .filter(pk=claim_id)
        .first()
    )
    if claim is None:
        raise InsuranceClaimReferenceUnavailable("The claim does not exist.")

    accepted = Decimal(accepted_amount_rial)
    rejected = Decimal(rejected_amount_rial)
    if accepted < 0 or rejected < 0 or accepted + rejected <= 0:
        raise InsuranceClaimConflict(
            "Accepted and rejected amounts must be non-negative and non-zero in total."
        )
    if not reason.strip():
        raise InsuranceClaimConflict("A review reason is required.")
    remaining = claim.remaining_amount_rial
    if accepted + rejected > remaining:
        raise InsuranceClaimConflict(
            f"Review allocation exceeds the remaining claim amount ({remaining} Rial)."
        )

    next_review = (claim.reviews.aggregate(value=Max("review_number"))["value"] or 0) + 1
    review = InsuranceClaimReview.objects.create(
        claim=claim,
        review_number=next_review,
        accepted_amount_rial=accepted,
        rejected_amount_rial=rejected,
        reason=reason.strip(),
        reviewed_by=actor,
    )
    claim.accepted_amount_rial += accepted
    claim.rejected_amount_rial += rejected
    if claim.accepted_amount_rial + claim.rejected_amount_rial == claim.claimed_amount_rial:
        if claim.rejected_amount_rial == 0:
            claim.status = InsuranceClaim.Status.ACCEPTED
        elif claim.accepted_amount_rial == 0:
            claim.status = InsuranceClaim.Status.REJECTED
        else:
            claim.status = InsuranceClaim.Status.PARTIAL
    else:
        claim.status = InsuranceClaim.Status.PARTIAL
    claim.save(update_fields=("accepted_amount_rial", "rejected_amount_rial", "status"))

    record_event(
        actor=actor,
        action="insurance.claim.reviewed",
        module="insurance",
        object_type="insurance_claim",
        object_id=str(claim.pk),
        before_data={
            "accepted_amount_rial": str(claim.accepted_amount_rial - accepted),
            "rejected_amount_rial": str(claim.rejected_amount_rial - rejected),
            "status": InsuranceClaim.Status.PENDING
            if claim.accepted_amount_rial == accepted and claim.rejected_amount_rial == rejected
            else "partial",
        },
        after_data={
            **claim_snapshot(claim),
            "review_number": review.review_number,
        },
        request=request,
    )
    return claim, review
