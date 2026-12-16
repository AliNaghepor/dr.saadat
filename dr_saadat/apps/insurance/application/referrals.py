"""Application commands for patient insurance referrals and fixed-capacity tracking."""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import OuterRef, Q, QuerySet, Subquery, Sum
from django.utils import timezone

from dr_saadat.apps.insurance.models import (
    InsuranceClaimLine,
    InsuranceContract,
    InsuranceReferral,
    InsuranceReferralStatusHistory,
    Insurer,
)
from dr_saadat.apps.patients.application.references import lock_patient


def _usable_latest_referrals(today: date) -> QuerySet[InsuranceReferral]:
    # Pick the newest letter before testing eligibility. An older valid letter
    # must not become selectable again if the latest was sent or has expired.
    newest = (
        InsuranceReferral.objects.filter(patient_id=OuterRef("patient_id"))
        .order_by(
            "-created_at",
            "-pk",
        )
        .values("pk")[:1]
    )
    active_contract = Q(contract__isnull=True) | (
        Q(contract__status=InsuranceContract.Status.ACTIVE, contract__valid_from__lte=today)
        & (Q(contract__valid_to__isnull=True) | Q(contract__valid_to__gte=today))
    )
    return InsuranceReferral.objects.filter(
        Q(issued_on__isnull=True) | Q(issued_on__lte=today),
        Q(expires_at__isnull=True) | Q(expires_at__gte=today),
        active_contract,
        pk=Subquery(newest),
        sent_at__isnull=True,
        insurer__is_active=True,
    )


def latest_valid_referral(patient_id: UUID, today: date) -> InsuranceReferral | None:
    return _usable_latest_referrals(today).filter(patient_id=patient_id).first()


def current_insurer_names(patient_ids: list[UUID], today: date) -> dict[UUID, str]:
    """Usable latest letter per patient, under the same rule as treatment registration."""
    return dict(
        _usable_latest_referrals(today)
        .filter(patient_id__in=patient_ids)
        .order_by()
        .values_list("patient_id", "insurer__name")
    )


class ReferralReferenceUnavailable(Exception):
    """The selected patient, insurer, or contract is unavailable."""


class ReferralStateConflict(Exception):
    """The referral cannot undergo the requested state transition."""


class ReferralDuplicate(Exception):
    """The referral number already exists for this insurer."""


def referral_snapshot(referral: InsuranceReferral) -> dict[str, Any]:
    from dr_saadat.apps.treatments.models import TreatmentItem

    used = (
        TreatmentItem.objects.filter(insurance_referral=referral)
        .exclude(status=TreatmentItem.Status.CANCELLED)
        .aggregate(total=Sum("insurance_share"))["total"]
        or 0
    )
    used_rial = int(used)
    cap = int(referral.cap_amount_rial)
    return {
        "id": str(referral.pk),
        "patient_id": str(referral.patient_id),
        "insurer_id": str(referral.insurer_id),
        "contract_id": str(referral.contract_id) if referral.contract_id else None,
        "referral_number": referral.referral_number,
        "policy_number": referral.policy_number,
        "cap_amount_rial": cap,
        "used_cap_rial": used_rial,
        "remaining_cap_rial": max(cap - used_rial, 0),
        "franchise_percent": str(referral.franchise_percent),
        "created_at": referral.created_at.isoformat(),
        "expiry_date": referral.expiry_date.isoformat() if referral.expiry_date else None,
        "is_sent": referral.is_sent,
        "sent_at": referral.sent_at.isoformat() if referral.sent_at else None,
        "alerts": referral.alerts(),
        "notes": referral.notes,
    }


@transaction.atomic
def create_referral(*, values: dict[str, Any], actor: Any) -> InsuranceReferral:
    if not lock_patient(values["patient_id"]):
        raise ReferralReferenceUnavailable("The selected patient does not exist.")
    contract = None
    insurer = None
    if values.get("insurer_id") is not None:
        insurer = (
            Insurer.objects.select_for_update()
            .filter(pk=values["insurer_id"], is_active=True)
            .first()
        )
        if insurer is None:
            raise ReferralReferenceUnavailable(
                "The selected insurer does not exist or is inactive."
            )
        if values.get("contract_id") is not None:
            contract = (
                InsuranceContract.objects.select_for_update()
                .filter(pk=values["contract_id"], insurer=insurer)
                .first()
            )
            if contract is None:
                raise ReferralReferenceUnavailable(
                    "The selected contract does not belong to this insurer."
                )
    else:
        contract = (
            InsuranceContract.objects.select_for_update()
            .select_related("insurer")
            .filter(pk=values["contract_id"])
            .first()
        )
        if contract is None:
            raise ReferralReferenceUnavailable("The selected insurance contract does not exist.")
        insurer = contract.insurer
        if not contract.is_valid_on():
            raise ReferralReferenceUnavailable(
                "The legacy insurance contract is not active and valid today."
            )

    expiry = values.get("expires_at", contract.valid_to if contract else None)
    if values.get("issued_on") and expiry and expiry < values["issued_on"]:
        raise ReferralReferenceUnavailable("پایان اعتبار پیش از تاریخ صدور است.")
    referral = InsuranceReferral.objects.create(
        issued_on=values.get("issued_on"),
        patient_id=values["patient_id"],
        insurer=insurer,
        contract=contract,
        expires_at=values.get("expires_at", contract.valid_to if contract else None),
        referral_number=values["referral_number"],
        policy_number=values.get("policy_number", ""),
        cap_amount_rial=values["cap_amount_rial"],
        franchise_percent=values["franchise_percent"],
        notes=values.get("notes", ""),
        created_by=actor,
    )
    return referral


@transaction.atomic
def set_referral_sent(
    referral_id: UUID, *, sent: bool, actor: Any, note: str = ""
) -> InsuranceReferral | None:
    referral = (
        InsuranceReferral.objects.select_for_update()
        .select_related("insurer")
        .filter(pk=referral_id)
        .first()
    )
    if referral is None:
        return None
    if referral.is_sent == sent:
        raise ReferralStateConflict("The referral already has the requested send state.")
    if not sent and InsuranceClaimLine.objects.filter(referral=referral).exists():
        raise ReferralStateConflict(
            "A referral with submitted claim lines cannot have its submission reverted."
        )
    if sent:
        referral.sent_at = timezone.now()
        referral.sent_by = actor
        action = "sent"
    else:
        referral.sent_at = None
        referral.sent_by = None
        action = "reverted"
    referral.save(update_fields=("sent_at", "sent_by", "updated_at"))
    InsuranceReferralStatusHistory.objects.create(
        referral=referral, action=action, changed_by=actor, note=note
    )
    return referral


def referral_remaining_capacity(referral: InsuranceReferral) -> int:
    """Return fixed remaining Rial capacity; cancelled treatment items release usage."""
    from dr_saadat.apps.treatments.models import TreatmentItem

    used = (
        TreatmentItem.objects.filter(insurance_referral=referral)
        .exclude(status=TreatmentItem.Status.CANCELLED)
        .aggregate(total=Sum("insurance_share"))["total"]
        or 0
    )
    return max(int(referral.cap_amount_rial) - int(used), 0)


def assert_referral_editable(referral: InsuranceReferral) -> None:
    if referral.is_sent:
        raise ReferralStateConflict(
            "Treatments cannot be added or edited after referral submission."
        )
