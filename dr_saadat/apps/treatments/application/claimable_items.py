"""Explicit read contract exposing claimable clinical facts to insurance."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from django.db import transaction

from dr_saadat.apps.treatments.models import TreatmentItem


@dataclass(frozen=True, slots=True)
class ClaimableTreatmentSnapshot:
    treatment_item_id: UUID
    treatment_session_id: UUID
    patient_id: UUID
    session_number: str
    session_date: date
    status: str
    treatment_code: str
    treatment_name: str
    treatment_price_rial: Decimal
    insurance_share_rial: Decimal
    insurance_only: bool
    referral_id: UUID | None
    referral_insurer_id: UUID | None
    referral_number: str
    referral_sent_at: datetime | None\n    referral_expires_at: date | None


@transaction.atomic
def lock_treatment_items_for_claim(
    treatment_item_ids: list[UUID],
) -> dict[UUID, ClaimableTreatmentSnapshot]:
    """Lock and snapshot clinical items without exposing clinical ORM models cross-module."""
    items = (
        TreatmentItem.objects.select_for_update(of=("self",))
        .select_related("session", "insurance_referral")
        .filter(pk__in=treatment_item_ids)
        .order_by("pk")
    )
    snapshots: dict[UUID, ClaimableTreatmentSnapshot] = {}
    for item in items:
        referral = item.insurance_referral
        snapshots[item.pk] = ClaimableTreatmentSnapshot(
            treatment_item_id=item.pk,
            treatment_session_id=item.session_id,
            patient_id=item.session.patient_id,
            session_number=item.session.session_number,
            session_date=item.session.session_date,
            status=item.status,
            treatment_code=item.treatment_code_snapshot,
            treatment_name=item.treatment_name_snapshot,
            treatment_price_rial=item.treatment_price_snapshot,
            insurance_share_rial=item.insurance_share,
            insurance_only=item.insurance_only,
            referral_id=item.insurance_referral_id,
            referral_insurer_id=referral.insurer_id if referral else None,
            referral_number=referral.referral_number if referral else "",
            referral_sent_at=referral.sent_at if referral else None,\n            referral_expires_at=referral.expires_at if referral else None,
        )
    return snapshots
