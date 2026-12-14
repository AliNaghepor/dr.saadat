"""Transactional treatment and tooth-chart application commands."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from dr_saadat.apps.appointments.application.references import appointment_matches_patient
from dr_saadat.apps.clinic.application.timezone import clinic_localdate
from dr_saadat.apps.identity.application.references import lock_active_staff_user
from dr_saadat.apps.insurance.application.calculations import (
    calculate_franchise_amount,
    round_rial_up,
)
from dr_saadat.apps.insurance.application.commands import resolve_tariff_version
from dr_saadat.apps.insurance.models import (
    InsuranceReferral,
    InsuranceTariffItem,
    Tariff,
)
from dr_saadat.apps.patients.application.references import lock_patient
from dr_saadat.apps.treatments.models import (
    PatientToothStatus,
    PatientToothStatusHistory,
    PatientToothSurfaceStatus,
    PatientToothSurfaceStatusHistory,
    Tooth,
    TreatmentItem,
    TreatmentItemHistory,
    TreatmentItemTooth,
    TreatmentSession,
    TreatmentSessionHistory,
    TreatmentSessionSequence,
)
from dr_saadat.apps.workdays.application.commands import (
    assert_workday_open,
    capture_treatment_financial_snapshot,
)
from dr_saadat.apps.workdays.models import TreatmentFinancialSnapshot
from dr_saadat.apps.workforce.application.doctors import (
    lock_active_doctor,
    lock_doctor,
)


class TreatmentReferenceUnavailable(Exception):
    """A patient, appointment, doctor, or assistant reference is unavailable."""


class TreatmentStateConflict(Exception):
    """A treatment record cannot undergo the requested state transition."""


class TreatmentInputInvalid(Exception):
    """A tooth or surface selection is invalid."""


SESSION_TRANSITIONS = {
    TreatmentSession.Status.OPEN: {
        TreatmentSession.Status.IN_PROGRESS,
        TreatmentSession.Status.COMPLETED,
        TreatmentSession.Status.CANCELLED,
    },
    TreatmentSession.Status.IN_PROGRESS: {
        TreatmentSession.Status.COMPLETED,
        TreatmentSession.Status.CANCELLED,
    },
    TreatmentSession.Status.COMPLETED: set(),
    TreatmentSession.Status.CANCELLED: set(),
}

ITEM_TRANSITIONS = {
    TreatmentItem.Status.PLANNED: {
        TreatmentItem.Status.IN_PROGRESS,
        TreatmentItem.Status.CANCELLED,
    },
    TreatmentItem.Status.IN_PROGRESS: {
        TreatmentItem.Status.COMPLETED,
        TreatmentItem.Status.NEEDS_CORRECTION,
        TreatmentItem.Status.STOPPED,
        TreatmentItem.Status.CANCELLED,
    },
    TreatmentItem.Status.NEEDS_CORRECTION: {
        TreatmentItem.Status.IN_PROGRESS,
        TreatmentItem.Status.COMPLETED,
        TreatmentItem.Status.CANCELLED,
    },
    TreatmentItem.Status.STOPPED: {
        TreatmentItem.Status.IN_PROGRESS,
        TreatmentItem.Status.COMPLETED,
        TreatmentItem.Status.CANCELLED,
    },
    TreatmentItem.Status.COMPLETED: {TreatmentItem.Status.NEEDS_CORRECTION},
    TreatmentItem.Status.CANCELLED: set(),
}


def _next_session_number() -> str:
    sequence = TreatmentSessionSequence.objects.select_for_update().filter(pk=1).first()
    if sequence is None:
        try:
            with transaction.atomic():
                sequence = TreatmentSessionSequence.objects.create(pk=1, next_number=1)
        except IntegrityError:
            sequence = TreatmentSessionSequence.objects.select_for_update().get(pk=1)

    number = sequence.next_number
    sequence.next_number += 1
    sequence.save(update_fields=["next_number"])
    return f"TR-{number:06d}"


def _session_snapshot(session: TreatmentSession) -> dict[str, Any]:
    return {
        "session_number": session.session_number,
        "patient_id": str(session.patient_id),
        "appointment_id": str(session.appointment_id) if session.appointment_id else None,
        "session_date": session.session_date.isoformat(),
        "status": session.status,
        "note": session.note,
    }


def _item_snapshot(item: TreatmentItem) -> dict[str, Any]:
    tooth_links = item.tooth_links.select_related("tooth").order_by(
        "tooth__fdi_code", "surface_code"
    )
    return {
        "tariff_id": str(item.tariff_id) if item.tariff_id else None,
        "tariff_reference_id": str(item.tariff_reference_id) if item.tariff_reference_id else None,
        "tariff_snapshot": item.tariff_snapshot,
        "treatment_name_snapshot": item.treatment_name_snapshot,
        "treatment_code_snapshot": item.treatment_code_snapshot,
        "treatment_price_snapshot": str(item.treatment_price_snapshot),
        "insurance_alternative_id": (
            str(item.insurance_alternative_id) if item.insurance_alternative_id else None
        ),
        "insurance_alternative_snapshot": item.insurance_alternative_snapshot,
        "insurance_alternative_mapping_id": (
            str(item.insurance_alternative_mapping_id)
            if item.insurance_alternative_mapping_id
            else None
        ),
        "insurance_alternative_tariff_snapshot": item.insurance_alternative_tariff_snapshot,
        "insurance_alternative_tariff_item_id": (
            str(item.insurance_alternative_tariff_item_id)
            if item.insurance_alternative_tariff_item_id
            else None
        ),
        "insurance_letter_id": str(item.insurance_letter_id) if item.insurance_letter_id else None,
        "insurance_letter_snapshot": item.insurance_letter_snapshot,
        "insurance_only": item.insurance_only,
        "hidden_from_reception": item.hidden_from_reception,
        "insurance_only_waiver_amount": format(item.insurance_only_waiver_amount, ".2f"),
        "doctor_id": str(item.doctor_id),
        "assistant_user_id": item.assistant_user_id,
        "discount_amount": str(item.discount_amount),
        "discount_reason": item.discount_reason,
        "insurance_share": str(item.insurance_share),
        "patient_share": str(item.patient_share),
        "status": item.status,
        "note": item.note,
        "teeth": [
            {
                "fdi_code": link.tooth.fdi_code,
                "surface_code": link.surface_code,
                "note": link.note,
            }
            for link in tooth_links
        ],
    }


def _validate_surface(tooth: Tooth, surface: str) -> None:
    upper = tooth.quadrant in {
        Tooth.Quadrant.UPPER_RIGHT,
        Tooth.Quadrant.UPPER_LEFT,
    }
    posterior = tooth.position >= 4
    if surface == TreatmentItemTooth.Surface.OCCLUSAL and not posterior:
        raise TreatmentInputInvalid("Occlusal surface is valid only for posterior teeth.")
    if surface == TreatmentItemTooth.Surface.INCISAL and posterior:
        raise TreatmentInputInvalid("Incisal surface is valid only for anterior teeth.")
    if surface == TreatmentItemTooth.Surface.PALATAL and not upper:
        raise TreatmentInputInvalid("Palatal surface is valid only for upper teeth.")
    if surface == TreatmentItemTooth.Surface.LINGUAL and upper:
        raise TreatmentInputInvalid("Lingual surface is valid only for lower teeth.")
    if surface == TreatmentItemTooth.Surface.BUCCAL and not posterior:
        raise TreatmentInputInvalid("Buccal surface is valid only for posterior teeth.")
    if surface == TreatmentItemTooth.Surface.FACIAL and posterior:
        raise TreatmentInputInvalid("Facial surface is valid only for anterior teeth.")


def _resolve_tooth_links(
    tooth_links: list[dict[str, Any]],
) -> list[tuple[Tooth, str, str]]:
    codes = [link["fdi_code"] for link in tooth_links]
    if len(codes) != len(set(codes)):
        raise TreatmentInputInvalid("A tooth may appear only once in a treatment item.")
    teeth = {tooth.fdi_code: tooth for tooth in Tooth.objects.filter(fdi_code__in=codes)}
    if len(teeth) != len(codes):
        raise TreatmentInputInvalid("One or more FDI tooth codes are not in the catalog.")

    resolved: list[tuple[Tooth, str, str]] = []
    for link in tooth_links:
        tooth = teeth[link["fdi_code"]]
        surfaces = link.get("surfaces") or [""]
        if len(surfaces) != len(set(surfaces)):
            raise TreatmentInputInvalid("A surface cannot be repeated for the same tooth.")
        for surface in surfaces:
            if surface:
                _validate_surface(tooth, surface)
            resolved.append((tooth, surface, link.get("note", "")))
    return resolved


@transaction.atomic
def create_treatment_session(
    *,
    patient_id: UUID,
    appointment_id: UUID | None,
    session_date: Any,
    note: str,
    actor: Any,
) -> TreatmentSession:
    assert_workday_open(session_date)
    if not lock_patient(patient_id):
        raise TreatmentReferenceUnavailable("The patient does not exist.")
    if appointment_id and not appointment_matches_patient(appointment_id, patient_id):
        raise TreatmentReferenceUnavailable(
            "The appointment does not belong to this patient or is no longer active."
        )

    session = TreatmentSession.objects.create(
        session_number=_next_session_number(),
        patient_id=patient_id,
        appointment_id=appointment_id,
        session_date=session_date,
        note=note,
        created_by=actor,
        updated_by=actor,
    )
    TreatmentSessionHistory.objects.create(
        session=session,
        change_type=TreatmentSessionHistory.ChangeType.CREATED,
        before_data=None,
        after_data=_session_snapshot(session),
        changed_by=actor,
    )
    return session


@transaction.atomic
def update_treatment_session(
    session_id: UUID, *, values: dict[str, Any], actor: Any
) -> TreatmentSession | None:
    snapshot = (
        TreatmentSession.objects.filter(pk=session_id)
        .only("patient_id", "updated_at", "session_date")
        .first()
    )
    if snapshot is None:
        return None
    assert_workday_open(snapshot.session_date)
    if not lock_patient(snapshot.patient_id):
        raise TreatmentReferenceUnavailable("The patient does not exist.")

    session = TreatmentSession.objects.select_for_update().get(pk=session_id)
    if session.updated_at != snapshot.updated_at:
        raise TreatmentStateConflict("The session changed concurrently. Reload and retry.")

    old_status = session.status
    new_status = values.get("status", old_status)
    if new_status != old_status:
        if new_status not in SESSION_TRANSITIONS[TreatmentSession.Status(old_status)]:
            raise TreatmentStateConflict("This treatment session status transition is not allowed.")
        if (
            new_status
            in {
                TreatmentSession.Status.COMPLETED,
                TreatmentSession.Status.CANCELLED,
            }
            and session.items.exclude(
                status__in=[
                    TreatmentItem.Status.COMPLETED,
                    TreatmentItem.Status.CANCELLED,
                    TreatmentItem.Status.STOPPED,
                ]
            ).exists()
        ):
            raise TreatmentStateConflict(
                "All treatment items must be closed before the session can be closed."
            )

    before = _session_snapshot(session)
    for field, value in values.items():
        setattr(session, field, value)
    session.updated_by = actor
    session.save()
    after = _session_snapshot(session)
    TreatmentSessionHistory.objects.create(
        session=session,
        change_type=(
            TreatmentSessionHistory.ChangeType.STATUS
            if old_status != session.status
            else TreatmentSessionHistory.ChangeType.UPDATED
        ),
        before_data=before,
        after_data=after,
        note=values.get("note", ""),
        changed_by=actor,
    )
    return session


def _active_insurer_catalogue_item(
    item_id: UUID,
    *,
    insurer_id: UUID | None = None,
) -> InsuranceTariffItem:
    items = (
        InsuranceTariffItem.objects.select_for_update()
        .select_related("tariff_version__insurer")
        .filter(
            pk=item_id,
            tariff_version__is_active=True,
            tariff_version__insurer__is_active=True,
        )
    )
    if insurer_id is not None:
        items = items.filter(tariff_version__insurer_id=insurer_id)
    item = items.first()
    if item is None:
        raise TreatmentReferenceUnavailable(
            "Select a service from the active tariff of the matching insurer."
        )
    return item


def _insurer_catalogue_item_snapshot(item: InsuranceTariffItem) -> dict[str, Any]:
    version = item.tariff_version
    return {
        "id": str(item.pk),
        "tariff_version_id": str(item.tariff_version_id),
        "version_number": version.version_number,
        "insurer_id": str(version.insurer_id),
        "insurer_code": version.insurer.code,
        "insurer_name": version.insurer.name,
        "code": item.code,
        "description": item.description,
        "price_rial": item.price_rial,
    }


def _obligation_source(item_id: UUID) -> str:
    return f"treatments:completed:{item_id}"


def _capture_completed_treatment(item: TreatmentItem, *, actor: Any) -> None:
    """Snapshot and post the patient share once, within the treatment transaction."""
    from dr_saadat.apps.finance.application.ledger import post_patient_entry
    from dr_saadat.apps.finance.models import PatientLedgerEntry

    had_snapshot = TreatmentFinancialSnapshot.objects.filter(treatment_item_id=item.pk).exists()
    snapshot = capture_treatment_financial_snapshot(treatment_item=item, actor=actor)
    # A previous completion, including legacy imports, is not a new financial event.
    if had_snapshot or snapshot.patient_share == 0:
        return
    if snapshot.patient_share != snapshot.patient_share.to_integral_value():
        raise TreatmentReferenceUnavailable("The patient share must be a whole Rial amount.")
    post_patient_entry(
        patient_id=item.session.patient_id,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=int(snapshot.patient_share),
        actor=actor,
        source_key=_obligation_source(item.pk),
        description="Completed treatment patient share",
        metadata={"treatment_item_id": str(item.pk)},
    )


def _lock_treatment_and_posting_workdays(service_date: Any) -> None:
    # Accounting records use the posting day's timestamp; both dates must be open.
    for day in sorted({service_date, timezone.localdate()}):
        assert_workday_open(day)


@transaction.atomic
def create_treatment_item(
    session_id: UUID, *, values: dict[str, Any], actor: Any, performed: bool = False
) -> TreatmentItem | None:
    if "hidden_from_reception" in values and not actor.has_perm("treatments.hidden.manage"):
        raise PermissionDenied("Treatment visibility management is not permitted.")
    session_snapshot = (
        TreatmentSession.objects.filter(pk=session_id).only("patient_id", "session_date").first()
    )
    if session_snapshot is None:
        return None
    if performed:
        _lock_treatment_and_posting_workdays(session_snapshot.session_date)
    else:
        assert_workday_open(session_snapshot.session_date)

    doctor_id = values["doctor_id"]
    if not lock_active_doctor(doctor_id):
        raise TreatmentReferenceUnavailable("The treating doctor is missing or inactive.")
    if not lock_patient(session_snapshot.patient_id):
        raise TreatmentReferenceUnavailable("The patient does not exist.")
    assistant_user_id = values.get("assistant_user_id")
    if assistant_user_id is not None and not lock_active_staff_user(assistant_user_id):
        raise TreatmentReferenceUnavailable("The selected assistant is missing or inactive.")

    session = TreatmentSession.objects.select_for_update().get(pk=session_id)
    if session.status not in {
        TreatmentSession.Status.OPEN,
        TreatmentSession.Status.IN_PROGRESS,
    }:
        raise TreatmentStateConflict("Items cannot be added to a closed treatment session.")

    values.pop("confirm_referral_cap_overflow", None)  # Legacy clients may still send it.
    insurance_only = values.pop("insurance_only", False)
    referral_id = values.pop("insurance_referral_id", None)
    referral = None
    if referral_id is not None:
        referral = (
            InsuranceReferral.objects.select_for_update()
            .select_related("insurer")
            .filter(pk=referral_id, patient_id=session.patient_id)
            .first()
        )
        if referral is None:
            raise TreatmentReferenceUnavailable(
                "The insurance referral does not belong to this patient."
            )
        if referral.is_sent:
            raise TreatmentStateConflict(
                "A submitted insurance referral cannot receive new treatments."
            )
        today = timezone.localdate()
        # Only new services use this rule. Existing monetary snapshots stay intact.
        from dr_saadat.apps.insurance.application.referrals import latest_valid_referral

        latest = latest_valid_referral(session.patient_id, today)
        if (
            latest is None
            or latest.pk != referral.pk
            or (referral.issued_on and session.session_date < referral.issued_on)
        ):
            raise TreatmentReferenceUnavailable("فقط آخرین معرفی‌نامه معتبر بیمار قابل استفاده است.")
        legacy_contract = referral.contract if referral.contract_id is not None else None
        legacy_contract_invalid = legacy_contract is not None and not legacy_contract.is_valid_on(
            session.session_date
        )
        if (
            not referral.insurer.is_active
            or (referral.expires_at is not None and referral.expires_at < session.session_date)
            or legacy_contract_invalid
        ):
            raise TreatmentReferenceUnavailable(
                "The insurance referral is expired or its insurer is inactive "
                "on the treatment date."
            )

    tariff_reference_id = values.pop("tariff_reference_id", None)
    primary_item_id = values.pop("primary_insurer_tariff_item_id", None)
    if primary_item_id is not None and tariff_reference_id is not None:
        raise TreatmentReferenceUnavailable("Choose only one primary tariff source.")
    if performed and referral is not None and primary_item_id is None:
        raise TreatmentReferenceUnavailable(
            "Select a primary service from the active tariff of the referral insurer."
        )

    mapping_id = values.pop("insurance_alternative_mapping_id", None)
    alternative_item_id = values.pop("insurance_alternative_tariff_item_id", None)
    if mapping_id is not None:
        raise TreatmentReferenceUnavailable(
            "Select a service from the insurer tariff version instead of a legacy mapping."
        )
    if tariff_reference_id is not None:
        tariff = (
            Tariff.objects.select_for_update()
            .select_related("category")
            .filter(pk=tariff_reference_id, is_active=True)
            .first()
        )
        if tariff is None:
            raise TreatmentReferenceUnavailable("The selected tariff is missing or inactive.")
        version = resolve_tariff_version(tariff.pk, on_date=session.session_date)
        if version is None:
            raise TreatmentReferenceUnavailable(
                "The selected tariff has no price version valid on the treatment date."
            )
        if version.price_rial > 999_999_999_999:
            raise TreatmentReferenceUnavailable(
                "The resolved tariff price exceeds the supported treatment price range."
            )
        price = Decimal(version.price_rial)
        discount = values.get("discount_amount", Decimal("0"))
        insurance_share = values.get("insurance_share", Decimal("0"))
        if discount > price:
            raise TreatmentReferenceUnavailable("Discount cannot exceed the tariff price.")
        net_price = price - discount
        patient_share = values.get("patient_share")
        if patient_share is None:
            patient_share = net_price - insurance_share
        if patient_share < 0 or insurance_share + patient_share != net_price:
            raise TreatmentReferenceUnavailable(
                "Insurance and patient shares must equal the server-resolved tariff price."
            )
        values.update(
            tariff_reference=tariff,
            tariff_id=tariff.pk,
            tariff_snapshot={
                "id": str(tariff.pk),
                "code": tariff.code,
                "name": tariff.name,
                "category_id": str(tariff.category_id),
                "category_code": tariff.category.code,
                "category_name": tariff.category.name,
                "version": {
                    "id": str(version.pk),
                    "version_number": version.version_number,
                    "price_rial": version.price_rial,
                    "valid_from": version.valid_from.isoformat(),
                    "valid_to": version.valid_to.isoformat() if version.valid_to else None,
                },
            },
            treatment_name_snapshot=tariff.name,
            treatment_code_snapshot=tariff.code,
            treatment_price_snapshot=price,
            patient_share=patient_share,
        )
    elif primary_item_id is not None:
        primary_item = _active_insurer_catalogue_item(
            primary_item_id,
            insurer_id=referral.insurer_id if referral else None,
        )
        price = Decimal(primary_item.price_rial)
        if price > 999_999_999_999:
            raise TreatmentReferenceUnavailable(
                "The resolved tariff price exceeds the supported treatment price range."
            )
        if values.get("discount_amount", Decimal("0")) > price:
            raise TreatmentReferenceUnavailable("Discount cannot exceed the tariff price.")
        values.update(
            tariff_reference=None,
            tariff_id=None,
            tariff_snapshot={
                "source": "insurer_catalogue",
                **_insurer_catalogue_item_snapshot(primary_item),
            },
            treatment_name_snapshot=primary_item.description[:250],
            treatment_code_snapshot=primary_item.code,
            treatment_price_snapshot=price,
        )
    else:
        values.update(tariff_reference=None, tariff_snapshot={})

    values.update(
        insurance_alternative_mapping=None,
        insurance_alternative_id=None,
        insurance_alternative_snapshot={},
        insurance_alternative_tariff_item=None,
        insurance_alternative_tariff_snapshot={},
    )
    if alternative_item_id is not None:
        if referral is None or (primary_item_id is None and tariff_reference_id is None):
            raise TreatmentReferenceUnavailable(
                "A replacement service requires a primary tariff and an insurance referral."
            )
        replacement_item = _active_insurer_catalogue_item(
            alternative_item_id,
            insurer_id=referral.insurer_id,
        )
        values["insurance_alternative_tariff_item"] = replacement_item
        values["insurance_alternative_tariff_snapshot"] = _insurer_catalogue_item_snapshot(
            replacement_item
        )

    if referral is not None:
        price = values["treatment_price_snapshot"]
        discount = values.get("discount_amount", Decimal("0"))
        selected_replacement = values.get("insurance_alternative_tariff_item")
        insurance_base = (
            Decimal(selected_replacement.price_rial) if selected_replacement is not None else price
        )
        if (
            price != price.to_integral_value()
            or insurance_base != insurance_base.to_integral_value()
            or discount != discount.to_integral_value()
        ):
            raise TreatmentReferenceUnavailable(
                "Referral-backed treatment amounts must be whole Rial values."
            )
        gross_amount = round_rial_up(price)
        insurance_base_amount = round_rial_up(insurance_base)
        if insurance_base_amount > gross_amount:
            raise TreatmentReferenceUnavailable(
                "مبلغ تعرفهٔ معادل بیمه نمی‌تواند بیشتر از قیمت خدمت واقعی باشد."
            )
        franchise_amount = calculate_franchise_amount(
            insurance_base_amount, referral.franchise_percent
        )
        theoretical_insurance_share = insurance_base_amount - franchise_amount
        used = TreatmentItem.objects.filter(insurance_referral=referral).exclude(
            status=TreatmentItem.Status.CANCELLED
        ).aggregate(total=Sum("insurance_share"))["total"] or Decimal("0")
        remaining = max(Decimal(referral.cap_amount_rial) - used, Decimal("0"))
        insurance_share = min(theoretical_insurance_share, remaining)
        patient_gross_share = gross_amount - insurance_share
        if insurance_only and (discount != 0 or values.get("discount_reason", "").strip()):
            raise TreatmentReferenceUnavailable(
                "Insurance-only treatment cannot include a patient discount."
            )
        if discount > patient_gross_share:
            raise TreatmentReferenceUnavailable(
                "Discount cannot exceed the calculated patient share."
            )
        values["insurance_only"] = insurance_only
        values["insurance_share"] = insurance_share
        values["patient_share"] = Decimal("0") if insurance_only else patient_gross_share - discount
        values["insurance_only_waiver_amount"] = (
            patient_gross_share - discount if insurance_only else Decimal("0")
        )
        values["insurance_referral"] = referral
        values["insurance_letter_id"] = referral.pk
        values["insurance_letter_snapshot"] = {
            "referral_id": str(referral.pk),
            "referral_number": referral.referral_number,
            "policy_number": referral.policy_number,
            "insurer_id": str(referral.insurer_id),
            "insurer_name": referral.insurer.name,
            "contract_id": str(referral.contract_id) if referral.contract_id else None,
            "issue_date": (referral.issued_on or clinic_localdate(referral.created_at)).isoformat(),
            "expiry_date": referral.expires_at.isoformat() if referral.expires_at else None,
            "franchise_percent": str(referral.franchise_percent),
            "insurance_only": insurance_only,
            "total_cap_rial": referral.cap_amount_rial,
            "remaining_cap_before_rial": int(remaining),
            "gross_service_amount_rial": int(gross_amount),
            "actual_service_amount_rial": int(gross_amount),
            "insurance_base_amount_rial": int(insurance_base_amount),
            "tariff_difference_patient_rial": max(int(gross_amount - insurance_base_amount), 0),
            "insurance_alternative_tariff_item_id": (
                str(selected_replacement.pk) if selected_replacement is not None else None
            ),
            "franchise_amount_rial": int(franchise_amount),
            "insurance_share_before_cap_rial": int(theoretical_insurance_share),
            "claimable_before_cap_rial": int(theoretical_insurance_share),
            "cap_overage_rial": int(theoretical_insurance_share - insurance_share),
            "actual_amount_limit_overage_rial": 0,
            "insurance_share_rial": int(insurance_share),
            "patient_share_rial": int(values["patient_share"]),
            "insurance_only_waiver_amount_rial": int(values["insurance_only_waiver_amount"]),
        }

    else:
        if insurance_only:
            raise TreatmentReferenceUnavailable(
                "Insurance-only treatment requires a registered insurance referral."
            )
        values["insurance_only"] = False
        values["insurance_only_waiver_amount"] = Decimal("0")
        price = values["treatment_price_snapshot"]
        discount = values.get("discount_amount", Decimal("0"))
        expected_patient_share = price - discount
        supplied_insurance_share = values.get("insurance_share", Decimal("0"))
        supplied_patient_share = values.get("patient_share")
        if supplied_insurance_share != 0:
            raise TreatmentReferenceUnavailable(
                "A treatment without an insurance referral is Mode A; insurer share must be zero."
            )
        if supplied_patient_share is not None and supplied_patient_share != expected_patient_share:
            raise TreatmentReferenceUnavailable(
                "A treatment without an insurance referral must be fully assigned to the patient."
            )
        values["insurance_share"] = Decimal("0")
        values["patient_share"] = expected_patient_share

    if performed:
        values["status"] = TreatmentItem.Status.COMPLETED
    resolved_links = _resolve_tooth_links(values.pop("tooth_links", []))
    item = TreatmentItem.objects.create(
        session=session,
        **values,
        created_by=actor,
        updated_by=actor,
    )
    TreatmentItemTooth.objects.bulk_create(
        [
            TreatmentItemTooth(
                treatment_item=item,
                tooth=tooth,
                surface_code=surface,
                note=link_note,
                created_by=actor,
            )
            for tooth, surface, link_note in resolved_links
        ]
    )
    TreatmentItemHistory.objects.create(
        treatment_item=item,
        change_type=TreatmentItemHistory.ChangeType.CREATED,
        before_data=None,
        after_data=_item_snapshot(item),
        changed_by=actor,
    )
    if performed:
        _capture_completed_treatment(item, actor=actor)
    return item


@transaction.atomic
def update_treatment_item(
    item_id: UUID, *, values: dict[str, Any], actor: Any
) -> TreatmentItem | None:
    if "hidden_from_reception" in values and not actor.has_perm("treatments.hidden.manage"):
        raise PermissionDenied("Treatment visibility management is not permitted.")
    snapshot = (
        TreatmentItem.objects.select_related("session")
        .filter(pk=item_id)
        .only(
            "session_id",
            "session__patient_id",
            "session__session_date",
            "doctor_id",
            "assistant_user_id",
            "updated_at",
            "insurance_referral_id",
        )
        .first()
    )
    if snapshot is None:
        return None
    if values.get("status") == TreatmentItem.Status.COMPLETED:
        _lock_treatment_and_posting_workdays(snapshot.session.session_date)
    else:
        assert_workday_open(snapshot.session.session_date)

    old_doctor_id = snapshot.doctor_id
    new_doctor_id = values.get("doctor_id", old_doctor_id)
    for doctor_id in sorted({old_doctor_id, new_doctor_id}, key=str):
        locked = (
            lock_active_doctor(doctor_id)
            if doctor_id == new_doctor_id and doctor_id != old_doctor_id
            else lock_doctor(doctor_id)
        )
        if not locked:
            raise TreatmentReferenceUnavailable("The selected doctor is missing or inactive.")

    if not lock_patient(snapshot.session.patient_id):
        raise TreatmentReferenceUnavailable("The patient does not exist.")

    if "assistant_user_id" in values and values["assistant_user_id"] is not None:
        if not lock_active_staff_user(values["assistant_user_id"]):
            raise TreatmentReferenceUnavailable("The selected assistant is missing or inactive.")

    session = TreatmentSession.objects.select_for_update().get(pk=snapshot.session_id)
    if session.status not in {
        TreatmentSession.Status.OPEN,
        TreatmentSession.Status.IN_PROGRESS,
    }:
        raise TreatmentStateConflict("Items in a closed treatment session cannot be edited.")

    values.pop("confirm_referral_cap_overflow", None)  # Legacy clients may still send it.
    requested_insurance_only = values.pop("insurance_only", None)
    referral = None
    if snapshot.insurance_referral_id is not None:
        referral = (
            InsuranceReferral.objects.select_for_update()
            .select_related("insurer")
            .get(pk=snapshot.insurance_referral_id)
        )
        if referral.is_sent:
            raise TreatmentStateConflict("A submitted insurance referral cannot be edited.")
        legacy_contract = referral.contract if referral.contract_id is not None else None
        legacy_contract_invalid = legacy_contract is not None and not legacy_contract.is_valid_on(
            session.session_date
        )
        if (
            not referral.insurer.is_active
            or (referral.expires_at is not None and referral.expires_at < session.session_date)
            or legacy_contract_invalid
        ):
            raise TreatmentReferenceUnavailable(
                "The insurance referral is expired or its insurer is inactive "
                "on the treatment date."
            )
    item = TreatmentItem.objects.select_for_update().get(pk=item_id)
    if item.updated_at != snapshot.updated_at:
        raise TreatmentStateConflict("The treatment item changed concurrently. Reload and retry.")

    if TreatmentFinancialSnapshot.objects.filter(treatment_item_id=item.pk).exists():
        financial_fields = {
            "discount_amount",
            "discount_reason",
            "insurance_share",
            "patient_share",
            "insurance_only",
        }
        if values.keys() & financial_fields or requested_insurance_only is not None:
            raise TreatmentStateConflict(
                "A completed treatment's financial allocation is immutable; "
                "use a separate financial correction."
            )

    if item.insurance_only and requested_insurance_only is False:
        raise TreatmentStateConflict(
            "Insurance-only treatment allocation is permanent; "
            "its waiver cannot become patient debt."
        )

    insurance_only = (
        item.insurance_only if requested_insurance_only is None else requested_insurance_only
    )
    old_status = item.status
    new_status = values.get("status", old_status)
    if (
        new_status != old_status
        and new_status not in ITEM_TRANSITIONS[TreatmentItem.Status(old_status)]
    ):
        raise TreatmentStateConflict("This treatment item status transition is not allowed.")

    if new_status != old_status and new_status in {
        TreatmentItem.Status.STOPPED,
        TreatmentItem.Status.CANCELLED,
    }:
        from dr_saadat.apps.finance.models import PatientLedgerEntry

        if PatientLedgerEntry.objects.filter(source_key=_obligation_source(item.pk)).exists():
            raise TreatmentStateConflict(
                "A billed treatment cannot be cancelled or stopped without a separate financial correction."
            )

    before = _item_snapshot(item)
    recalculate_allocation = bool(
        {"discount_amount", "insurance_share", "patient_share"} & values.keys()
        or requested_insurance_only is not None
    )
    if insurance_only and values.get("discount_reason", item.discount_reason).strip():
        raise TreatmentReferenceUnavailable(
            "Insurance-only treatment cannot include a patient discount."
        )
    # Note, doctor and status changes never recalculate previously recorded financial facts.
    if referral is not None and recalculate_allocation:
        try:
            saved_franchise = Decimal(str(item.insurance_letter_snapshot["franchise_percent"]))
        except (KeyError, TypeError, InvalidOperation) as exc:
            raise TreatmentStateConflict(
                "The original referral franchise snapshot is unavailable; use a financial correction."
            ) from exc
        if not saved_franchise.is_finite() or not 0 <= saved_franchise <= 100:
            raise TreatmentStateConflict("The original referral franchise snapshot is invalid.")
        discount = values.get("discount_amount", item.discount_amount)
        price = item.treatment_price_snapshot
        if price != price.to_integral_value() or discount != discount.to_integral_value():
            raise TreatmentReferenceUnavailable(
                "Referral-backed treatment amounts must be whole Rial values."
            )
        replacement_item = item.insurance_alternative_tariff_item
        insurance_base = (
            Decimal(replacement_item.price_rial) if replacement_item is not None else price
        )
        if insurance_base != insurance_base.to_integral_value():
            raise TreatmentReferenceUnavailable(
                "The saved insurer tariff base must be a whole Rial amount."
            )
        gross_amount = round_rial_up(price)
        insurance_base_amount = round_rial_up(insurance_base)
        if insurance_base_amount > gross_amount:
            raise TreatmentStateConflict(
                "مبلغ تعرفهٔ معادل بیمه نمی‌تواند بیشتر از قیمت خدمت واقعی باشد."
            )
        franchise_amount = calculate_franchise_amount(insurance_base_amount, saved_franchise)
        theoretical_insurance_share = insurance_base_amount - franchise_amount
        used = TreatmentItem.objects.filter(insurance_referral=referral).exclude(
            status=TreatmentItem.Status.CANCELLED
        ).exclude(pk=item.pk).aggregate(total=Sum("insurance_share"))["total"] or Decimal("0")
        remaining = max(Decimal(referral.cap_amount_rial) - used, Decimal("0"))
        insurance_share = min(theoretical_insurance_share, remaining)
        patient_gross_share = gross_amount - insurance_share
        if insurance_only and (
            discount != 0 or values.get("discount_reason", item.discount_reason).strip()
        ):
            raise TreatmentReferenceUnavailable(
                "Insurance-only treatment cannot include a patient discount."
            )
        if discount > patient_gross_share:
            raise TreatmentReferenceUnavailable(
                "Discount cannot exceed the calculated patient share."
            )
        values["insurance_only"] = insurance_only
        values["insurance_share"] = insurance_share
        values["patient_share"] = Decimal("0") if insurance_only else patient_gross_share - discount
        values["insurance_only_waiver_amount"] = (
            patient_gross_share - discount if insurance_only else Decimal("0")
        )
        values["insurance_letter_snapshot"] = {
            "referral_id": str(referral.pk),
            "referral_number": referral.referral_number,
            "policy_number": referral.policy_number,
            "insurer_id": str(referral.insurer_id),
            "insurer_name": referral.insurer.name,
            "contract_id": str(referral.contract_id) if referral.contract_id else None,
            "issue_date": item.insurance_letter_snapshot.get("issue_date"),
            "expiry_date": item.insurance_letter_snapshot.get("expiry_date"),
            "franchise_percent": str(saved_franchise),
            "total_cap_rial": referral.cap_amount_rial,
            "remaining_cap_before_rial": int(remaining),
            "gross_service_amount_rial": int(gross_amount),
            "actual_service_amount_rial": int(gross_amount),
            "insurance_base_amount_rial": int(insurance_base_amount),
            "tariff_difference_patient_rial": max(int(gross_amount - insurance_base_amount), 0),
            "insurance_alternative_tariff_item_id": (
                str(replacement_item.pk) if replacement_item is not None else None
            ),
            "franchise_amount_rial": int(franchise_amount),
            "insurance_share_before_cap_rial": int(theoretical_insurance_share),
            "claimable_before_cap_rial": int(theoretical_insurance_share),
            "cap_overage_rial": int(theoretical_insurance_share - insurance_share),
            "actual_amount_limit_overage_rial": 0,
            "insurance_share_rial": int(insurance_share),
            "patient_share_rial": int(values["patient_share"]),
            "insurance_only_waiver_amount_rial": int(values["insurance_only_waiver_amount"]),
        }
    elif {
        "discount_amount",
        "insurance_share",
        "patient_share",
    } & values.keys() or requested_insurance_only is not None:
        discount = values.get("discount_amount", item.discount_amount)
        expected_patient_share = item.treatment_price_snapshot - discount
        supplied_insurance_share = values.get("insurance_share", item.insurance_share)
        supplied_patient_share = values.get("patient_share", expected_patient_share)
        if supplied_insurance_share != 0:
            raise TreatmentReferenceUnavailable(
                "A treatment without an insurance referral is Mode A; insurer share must be zero."
            )
        if supplied_patient_share != expected_patient_share:
            raise TreatmentReferenceUnavailable(
                "A treatment without an insurance referral must be fully assigned to the patient."
            )
        if insurance_only:
            raise TreatmentReferenceUnavailable(
                "Insurance-only treatment requires a registered insurance referral."
            )
        values["insurance_only"] = False
        values["insurance_only_waiver_amount"] = Decimal("0")
        values["insurance_share"] = Decimal("0")
        values["patient_share"] = expected_patient_share

    for field, value in values.items():
        setattr(item, field, value)
    item.updated_by = actor
    item.save()
    after = _item_snapshot(item)
    TreatmentItemHistory.objects.create(
        treatment_item=item,
        change_type=(
            TreatmentItemHistory.ChangeType.STATUS
            if old_status != item.status
            else TreatmentItemHistory.ChangeType.UPDATED
        ),
        before_data=before,
        after_data=after,
        note=values.get("note", ""),
        changed_by=actor,
    )
    if item.status == TreatmentItem.Status.COMPLETED and old_status != item.status:
        _capture_completed_treatment(item, actor=actor)
    return item


@transaction.atomic
def reverse_completed_treatment(item_id: UUID, *, reason: str, actor: Any) -> TreatmentItem:
    """Reverse an unclaimed, unsettled treatment without deleting immutable evidence."""
    from dr_saadat.apps.finance.application.ledger import (
        allocate_patient_credit,
        post_patient_entry,
    )
    from dr_saadat.apps.finance.models import (
        PatientAccount,
        PatientInstallmentPlan,
        PatientLedgerAllocation,
        PatientLedgerEntry,
    )
    from dr_saadat.apps.identity.application_reception import is_reception
    from dr_saadat.apps.insurance.models import InsuranceClaimLine
    from dr_saadat.apps.workforce.models import DoctorCommissionAccrual

    profile = getattr(actor, "identity_profile", None)
    if (
        not getattr(actor, "is_authenticated", False)
        or not getattr(actor, "is_active", False)
        or not actor.has_perm("treatments.update")
        or not actor.has_perm("treatments.approve")
        or is_reception(actor)
        or (
            not actor.is_superuser
            and (
                profile is None
                or profile.is_locked
                or not profile.roles.filter(code="manager", is_active=True).exists()
            )
        )
    ):
        raise PermissionDenied("Only an authorized manager can reverse a treatment.")
    reason = reason.strip()
    if not reason or len(reason) > 500:
        raise TreatmentInputInvalid("علت حذف درمان الزامی است و حداکثر ۵۰۰ نویسه دارد.")

    original = TreatmentItem.objects.select_related("session").filter(pk=item_id).first()
    if original is None:
        raise TreatmentReferenceUnavailable("درمان یافت نشد.")
    _lock_treatment_and_posting_workdays(original.session.session_date)
    if not lock_doctor(original.doctor_id) or not lock_patient(original.session.patient_id):
        raise TreatmentReferenceUnavailable("بیمار یا پزشک یافت نشد.")
    TreatmentSession.objects.select_for_update().get(pk=original.session_id)
    referral = None
    if original.insurance_referral_id:
        referral = InsuranceReferral.objects.select_for_update().get(
            pk=original.insurance_referral_id
        )
    item = TreatmentItem.objects.select_for_update().get(pk=item_id)
    if item.updated_at != original.updated_at:
        raise TreatmentStateConflict("درمان تغییر کرده است؛ دوباره بارگذاری کنید.")
    if item.status == TreatmentItem.Status.CANCELLED:
        raise TreatmentStateConflict("این درمان قبلاً حذف شده است.")
    if item.status != TreatmentItem.Status.COMPLETED:
        raise TreatmentStateConflict("این عملیات فقط برای درمان تکمیل‌شده است.")
    if (referral and referral.is_sent) or InsuranceClaimLine.objects.filter(
        treatment_item_id=item.pk
    ).exists():
        raise TreatmentStateConflict("ابتدا سند ارسال‌شده بیمه باید اصلاح شود.")
    if item.insurance_letter_id and not item.insurance_referral_id:
        raise TreatmentStateConflict("ارجاع بیمه قدیمی نیازمند اصلاح اختصاصی است.")
    if DoctorCommissionAccrual.objects.filter(treatment_item_id=item.pk).exists():
        raise TreatmentStateConflict("ابتدا پورسانت ثبت‌شده پزشک باید اصلاح شود.")

    snapshot = TreatmentFinancialSnapshot.objects.filter(treatment_item_id=item.pk).first()
    if snapshot is None:
        raise TreatmentStateConflict("سند مالی اصلی درمان یافت نشد.")
    account = (
        PatientAccount.objects.select_for_update()
        .filter(patient_id=original.session.patient_id)
        .first()
    )
    if account and PatientInstallmentPlan.objects.filter(account=account).exists():
        raise TreatmentStateConflict("ابتدا برنامه اقساط این بیمار باید بررسی و اصلاح شود.")
    obligation = (
        PatientLedgerEntry.objects.select_for_update()
        .filter(source_key=_obligation_source(item.pk))
        .first()
    )
    if snapshot.patient_share:
        if (
            obligation is None
            or account is None
            or obligation.account_id != account.pk
            or obligation.entry_type != PatientLedgerEntry.EntryType.OBLIGATION
            or obligation.amount_rial != snapshot.patient_share
        ):
            raise TreatmentStateConflict("سند بدهی درمان با مبلغ ثبت‌شده سازگار نیست.")
        if PatientLedgerAllocation.objects.filter(obligation_entry=obligation).exists():
            raise TreatmentStateConflict("ابتدا تخصیص پرداخت به این بدهی باید اصلاح شود.")
        credit = post_patient_entry(
            patient_id=original.session.patient_id,
            entry_type=PatientLedgerEntry.EntryType.CREDIT,
            amount_rial=obligation.amount_rial,
            actor=actor,
            source_key=f"treatments:reversed:{item.pk}",
            description="Treatment obligation reversal",
            reason=reason,
            metadata={
                "treatment_item_id": str(item.pk),
                "reversed_entry_id": str(obligation.pk),
            },
        )
        # Consume the compensating credit against its own obligation, not a new one.
        allocate_patient_credit(
            credit_entry_id=credit.pk,
            obligation_entry_id=obligation.pk,
            amount_rial=obligation.amount_rial,
            actor=actor,
            source_key=f"treatments:reverse-allocation:{item.pk}",
        )
    elif obligation is not None:
        raise TreatmentStateConflict("برای درمان بدون سهم بیمار سند بدهی غیرمنتظره وجود دارد.")

    before = _item_snapshot(item)
    item.status = TreatmentItem.Status.CANCELLED
    item.updated_by = actor
    item.save(update_fields=("status", "updated_by", "updated_at"))
    TreatmentItemHistory.objects.create(
        treatment_item=item,
        change_type=TreatmentItemHistory.ChangeType.STATUS,
        before_data=before,
        after_data=_item_snapshot(item),
        note=reason,
        changed_by=actor,
    )
    return item


@transaction.atomic
def update_patient_tooth_surface_status(
    *,
    patient_id: UUID,
    fdi_code: str,
    surface_code: str,
    status: str,
    recorded_on: Any,
    note: str,
    actor: Any,
) -> PatientToothSurfaceStatus:
    assert_workday_open(recorded_on)
    if not lock_patient(patient_id):
        raise TreatmentReferenceUnavailable("The patient does not exist.")
    tooth = Tooth.objects.filter(fdi_code=fdi_code).first()
    if tooth is None:
        raise TreatmentReferenceUnavailable("The FDI tooth code is not in the catalog.")
    if surface_code not in TreatmentItemTooth.Surface.values:
        raise TreatmentInputInvalid("The selected anatomical surface is not supported.")
    _validate_surface(tooth, surface_code)

    record = (
        PatientToothSurfaceStatus.objects.select_for_update()
        .filter(patient_id=patient_id, tooth=tooth, surface_code=surface_code)
        .first()
    )
    before = (
        {
            "status": record.status,
            "recorded_on": record.recorded_on.isoformat(),
            "note": record.note,
        }
        if record is not None
        else None
    )
    if record is None:
        record = PatientToothSurfaceStatus.objects.create(
            patient_id=patient_id,
            tooth=tooth,
            surface_code=surface_code,
            status=status,
            recorded_on=recorded_on,
            note=note,
            created_by=actor,
            updated_by=actor,
        )
    else:
        record.status = status
        record.recorded_on = recorded_on
        record.note = note
        record.updated_by = actor
        record.save()

    after = {
        "status": record.status,
        "recorded_on": record.recorded_on.isoformat(),
        "note": record.note,
    }
    PatientToothSurfaceStatusHistory.objects.create(
        patient_id=patient_id,
        tooth=tooth,
        surface_code=surface_code,
        old_status=before["status"] if before else "",
        new_status=status,
        before_data=before,
        after_data=after,
        note=note[:250],
        changed_by=actor,
    )
    return record


@transaction.atomic
def update_patient_tooth_status(
    *,
    patient_id: UUID,
    fdi_code: str,
    status: str,
    recorded_on: Any,
    note: str,
    actor: Any,
) -> PatientToothStatus:
    assert_workday_open(recorded_on)
    if not lock_patient(patient_id):
        raise TreatmentReferenceUnavailable("The patient does not exist.")
    tooth = Tooth.objects.filter(fdi_code=fdi_code).first()
    if tooth is None:
        raise TreatmentReferenceUnavailable("The FDI tooth code is not in the catalog.")

    record = (
        PatientToothStatus.objects.select_for_update()
        .filter(patient_id=patient_id, tooth=tooth)
        .first()
    )
    before = (
        {
            "status": record.status,
            "recorded_on": record.recorded_on.isoformat(),
            "note": record.note,
        }
        if record is not None
        else None
    )
    if record is None:
        record = PatientToothStatus.objects.create(
            patient_id=patient_id,
            tooth=tooth,
            status=status,
            recorded_on=recorded_on,
            note=note,
            created_by=actor,
            updated_by=actor,
        )
    else:
        record.status = status
        record.recorded_on = recorded_on
        record.note = note
        record.updated_by = actor
        record.save()

    after = {
        "status": record.status,
        "recorded_on": record.recorded_on.isoformat(),
        "note": record.note,
    }
    PatientToothStatusHistory.objects.create(
        patient_id=patient_id,
        tooth=tooth,
        old_status=before["status"] if before else "",
        new_status=status,
        before_data=before,
        after_data=after,
        note=note[:250],
        changed_by=actor,
    )
    return record
