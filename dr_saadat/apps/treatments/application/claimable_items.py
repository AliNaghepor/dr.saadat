"""Explicit query contracts exposing claimable clinical facts to insurance."""

from dataclasses import dataclass
from typing import Any
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from django.db.models import QuerySet

from dr_saadat.apps.treatments.models import TreatmentItem, TreatmentSession


@dataclass(frozen=True, slots=True)
class TreatmentClaimReference:
    treatment_item_id: UUID
    patient_id: UUID
    session_id: UUID
    referral_id: UUID | None


@dataclass(frozen=True, slots=True)
class ClaimableTreatmentSnapshot:
    treatment_item_id: UUID
    treatment_session_id: UUID
    patient_id: UUID
    session_number: str
    session_date: date
    tooth_details: list[dict[str, str]]
    insurance_service_snapshot: dict[str, Any]
    status: str
    treatment_code: str
    treatment_name: str
    treatment_price_rial: Decimal
    insurance_share_rial: Decimal
    insurance_only: bool
    referral_id: UUID | None
    referral_patient_id: UUID | None
    referral_insurer_id: UUID | None
    referral_number: str
    referral_sent_at: datetime | None
    referral_expires_at: date | None


def get_treatment_item_claim_references(
    treatment_item_ids: list[UUID],
) -> dict[UUID, TreatmentClaimReference]:
    """Read stable identifiers needed to acquire locks in the owning modules' order."""
    rows = TreatmentItem.objects.filter(pk__in=treatment_item_ids).values_list(
        "pk",
        "session__patient_id",
        "session_id",
        "insurance_referral_id",
    )
    return {
        item_id: TreatmentClaimReference(
            treatment_item_id=item_id,
            patient_id=patient_id,
            session_id=session_id,
            referral_id=referral_id,
        )
        for item_id, patient_id, session_id, referral_id in rows
    }


def lock_treatment_sessions_for_claim(session_ids: set[UUID]) -> set[UUID]:
    """Lock clinical sessions after patients and before insurer referrals."""
    return set(
        TreatmentSession.objects.select_for_update()
        .filter(pk__in=session_ids)
        .order_by("pk")
        .values_list("pk", flat=True)
    )


def lock_treatment_items_for_claim(
    treatment_item_ids: list[UUID],
) -> dict[UUID, ClaimableTreatmentSnapshot]:
    """Lock item rows after their patient, session, and referral dependencies."""
    items: QuerySet[TreatmentItem] = (
        TreatmentItem.objects.select_for_update(of=("self",))
        .select_related("session", "insurance_referral")
        .prefetch_related("tooth_links__tooth")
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
            tooth_details=[
                {
                    "fdi_code": link.tooth.fdi_code,
                    "surface_code": link.surface_code,
                }
                for link in item.tooth_links.all()
            ],
            insurance_service_snapshot=(
                dict(item.insurance_alternative_tariff_snapshot)
                if item.insurance_alternative_tariff_snapshot
                else {
                    "code": item.treatment_code_snapshot,
                    "description": item.treatment_name_snapshot,
                    "price_rial": str(item.treatment_price_snapshot),
                }
            ),
            status=item.status,
            treatment_code=item.treatment_code_snapshot,
            treatment_name=item.treatment_name_snapshot,
            treatment_price_rial=item.treatment_price_snapshot,
            insurance_share_rial=item.insurance_share,
            insurance_only=item.insurance_only,
            referral_id=item.insurance_referral_id,
            referral_patient_id=referral.patient_id if referral else None,
            referral_insurer_id=referral.insurer_id if referral else None,
            referral_number=referral.referral_number if referral else "",
            referral_sent_at=referral.sent_at if referral else None,
            referral_expires_at=referral.expires_at if referral else None,
        )
    return snapshots
