"""Regression tests for insurer claim batches, review, and partial receipts."""

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from dr_saadat.apps.identity.models import IdentityProfile
from dr_saadat.apps.insurance.application.claims import (
    ClaimDuplicate,
    ClaimInputInvalid,
    create_claim_batch,
    record_insurance_receipt,
    review_claim_batch,
)
from dr_saadat.apps.insurance.application.referrals import (
    ReferralStateConflict,
    set_referral_sent,
)
from dr_saadat.apps.insurance.models import (
    InsuranceClaimBatch,
    InsuranceClaimLine,
    InsuranceClaimReview,
    InsuranceReceipt,
    InsuranceReceiptAllocation,
    InsuranceReferral,
    Insurer,
)
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.treatments.models import TreatmentItem, TreatmentSession

User = get_user_model()


def _actor() -> Any:
    count = User.objects.count() + 1
    user = User.objects.create_superuser(
        username=f"claim-test-{count}",
        email=f"claim-test-{count}@example.test",
        password="Strong-test-password-123",
    )
    IdentityProfile.objects.create(user=user)
    return user


def _referral(actor: Any) -> tuple[Insurer, InsuranceReferral, Patient]:
    count = Insurer.objects.count() + 1
    insurer = Insurer.objects.create(
        code=f"CLAIM-{count}",
        name=f"Claim test insurer {count}",
        created_by=actor,
        updated_by=actor,
    )
    patient = Patient.objects.create(
        file_number=f"{count:08d}",
        alternate_identifier=f"CLAIM-PAT-{count}",
        first_name="Test",
        last_name=f"Claim patient {count}",
        created_by=actor,
        updated_by=actor,
    )
    referral = InsuranceReferral.objects.create(
        patient_id=patient.pk,
        insurer=insurer,
        expires_at=date(2027, 12, 31),
        referral_number=f"REF-{count}",
        cap_amount_rial=10_000_000,
        franchise_percent=Decimal("10.00"),
        created_by=actor,
    )
    set_referral_sent(referral.pk, sent=True, actor=actor, note="Submitted for insurer")
    return insurer, referral, patient


def _completed_item(
    actor: Any,
    referral: InsuranceReferral,
    patient: Patient,
    *,
    insurance_only: bool = False,
) -> TreatmentItem:
    session = TreatmentSession.objects.create(
        session_number=f"TR-{TreatmentSession.objects.count() + 1:06d}",
        patient_id=patient.pk,
        session_date=date(2026, 12, 1),
        created_by=actor,
        updated_by=actor,
    )
    return TreatmentItem.objects.create(
        session=session,
        insurance_referral=referral,
        treatment_name_snapshot="Dental restoration",
        treatment_code_snapshot="REST-01",
        treatment_price_snapshot=Decimal("1000.00"),
        insurance_only=insurance_only,
        insurance_only_waiver_amount=Decimal("100.00") if insurance_only else Decimal("0.00"),
        doctor_id=uuid4(),
        insurance_share=Decimal("900.00"),
        patient_share=Decimal("0.00") if insurance_only else Decimal("100.00"),
        status=TreatmentItem.Status.COMPLETED,
        created_by=actor,
        updated_by=actor,
    )


@pytest.mark.django_db
def test_claim_batch_snapshots_completed_items_and_prevents_duplicate_claims() -> None:
    actor = _actor()
    insurer, referral, patient = _referral(actor)
    regular = _completed_item(actor, referral, patient)
    insurance_only = _completed_item(actor, referral, patient, insurance_only=True)

    batch = create_claim_batch(
        values={
            "insurer_id": insurer.pk,
            "referral_ids": [referral.pk],
            "note": "December submission",
        },
        actor=actor,
    )

    lines = list(batch.lines.order_by("treatment_item_id"))
    assert batch.status == InsuranceClaimBatch.Status.SUBMITTED
    assert batch.batch_number.startswith("IC-")
    assert len(lines) == 2
    assert {line.treatment_item_id for line in lines} == {regular.pk, insurance_only.pk}
    assert all(line.claimed_amount_rial == 900 for line in lines)
    assert any(line.service_snapshot["insurance_only"] for line in lines)
    assert insurance_only.patient_share == Decimal("0.00")
    assert insurance_only.insurance_only_waiver_amount == Decimal("100.00")

    with pytest.raises(ReferralStateConflict):
        set_referral_sent(referral.pk, sent=False, actor=actor)
    with pytest.raises(ClaimDuplicate):
        create_claim_batch(
            values={"insurer_id": insurer.pk, "referral_ids": [referral.pk]},
            actor=actor,
        )


@pytest.mark.django_db
def test_claim_review_requires_exact_amounts_and_a_reason_for_rejection() -> None:
    actor = _actor()
    insurer, referral, patient = _referral(actor)
    _completed_item(actor, referral, patient)
    batch = create_claim_batch(
        values={"insurer_id": insurer.pk, "referral_ids": [referral.pk]},
        actor=actor,
    )
    line = batch.lines.get()

    with pytest.raises(ClaimInputInvalid):
        review_claim_batch(
            batch.pk,
            decisions=[
                {
                    "claim_line_id": line.pk,
                    "approved_amount_rial": 700,
                    "rejected_amount_rial": 100,
                }
            ],
            actor=actor,
        )
    with pytest.raises(ClaimInputInvalid):
        review_claim_batch(
            batch.pk,
            decisions=[
                {
                    "claim_line_id": line.pk,
                    "approved_amount_rial": 700,
                    "rejected_amount_rial": 200,
                }
            ],
            actor=actor,
        )
    assert InsuranceClaimReview.objects.count() == 0
    assert line.approved_amount_rial == 0


@pytest.mark.django_db
def test_partial_review_and_receipts_reconcile_without_patient_debt() -> None:
    actor = _actor()
    insurer, referral, patient = _referral(actor)
    item = _completed_item(actor, referral, patient, insurance_only=True)
    batch = create_claim_batch(
        values={"insurer_id": insurer.pk, "referral_ids": [referral.pk]},
        actor=actor,
    )
    line = batch.lines.get()

    reviewed = review_claim_batch(
        batch.pk,
        decisions=[
            {
                "claim_line_id": line.pk,
                "approved_amount_rial": 700,
                "rejected_amount_rial": 200,
                "rejection_reason": "Insurer tariff limit",
            }
        ],
        actor=actor,
    )
    assert reviewed is not None
    assert reviewed.status == InsuranceClaimBatch.Status.REVIEWED
    assert line.reviews.get().rejected_amount_rial == 200

    first = record_insurance_receipt(
        values={
            "insurer_id": insurer.pk,
            "receipt_number": "BANK-001",
            "received_date": date(2026, 12, 2),
            "amount_rial": 250,
            "allocations": [{"claim_line_id": line.pk, "amount_rial": 250}],
        },
        actor=actor,
    )
    line.refresh_from_db()
    batch.refresh_from_db()
    assert line.received_amount_rial == 250
    assert line.status == InsuranceClaimLine.Status.PARTIALLY_PAID
    assert batch.status == InsuranceClaimBatch.Status.PARTIALLY_PAID
    assert first.allocations.get().amount_rial == 250

    second = record_insurance_receipt(
        values={
            "insurer_id": insurer.pk,
            "receipt_number": "BANK-002",
            "received_date": date(2026, 12, 3),
            "amount_rial": 450,
            "allocations": [{"claim_line_id": line.pk, "amount_rial": 450}],
        },
        actor=actor,
    )
    line.refresh_from_db()
    batch.refresh_from_db()
    assert line.received_amount_rial == 700
    assert line.status == InsuranceClaimLine.Status.PAID
    assert batch.status == InsuranceClaimBatch.Status.PAID
    assert InsuranceReceiptAllocation.objects.filter(claim_line=line).count() == 2
    assert InsuranceReceipt.objects.count() == 2
    item.refresh_from_db()
    assert item.patient_share == Decimal("0.00")
    assert item.insurance_only_waiver_amount == Decimal("100.00")
    assert sum(a.amount_rial for a in second.allocations.all()) == 450


@pytest.mark.django_db
def test_receipt_allocation_cannot_exceed_approved_claim_amount() -> None:
    actor = _actor()
    insurer, referral, patient = _referral(actor)
    _completed_item(actor, referral, patient)
    batch = create_claim_batch(
        values={"insurer_id": insurer.pk, "referral_ids": [referral.pk]},
        actor=actor,
    )
    line = batch.lines.get()
    review_claim_batch(
        batch.pk,
        decisions=[
            {
                "claim_line_id": line.pk,
                "approved_amount_rial": 600,
                "rejected_amount_rial": 300,
                "rejection_reason": "Partial rejection",
            }
        ],
        actor=actor,
    )

    with pytest.raises(ClaimInputInvalid):
        record_insurance_receipt(
            values={
                "insurer_id": insurer.pk,
                "receipt_number": "BANK-OVER",
                "received_date": date(2026, 12, 2),
                "amount_rial": 601,
                "allocations": [{"claim_line_id": line.pk, "amount_rial": 601}],
            },
            actor=actor,
        )
    assert InsuranceReceipt.objects.count() == 0
    assert InsuranceReceiptAllocation.objects.count() == 0


@pytest.mark.django_db
def test_claim_and_receipt_api_serialization_and_workflow() -> None:
    actor = _actor()
    insurer, referral, patient = _referral(actor)
    _completed_item(actor, referral, patient)
    client = APIClient()
    client.force_authenticate(user=actor)

    created = client.post(
        "/api/v1/insurance/claims/batches/",
        {
            "insurer_id": str(insurer.pk),
            "referral_ids": [str(referral.pk)],
            "note": "API submission",
        },
        format="json",
    )
    assert created.status_code == 201, created.data
    assert created.data["batch_number"].startswith("IC-")
    line = created.data["lines"][0]
    assert line["claimed_amount_rial"] == 900
    assert line["referral_id"] == str(referral.pk)

    reviewed = client.post(
        f"/api/v1/insurance/claims/batches/{created.data['id']}/review/",
        {
            "decisions": [
                {
                    "claim_line_id": line["id"],
                    "approved_amount_rial": 800,
                    "rejected_amount_rial": 100,
                    "rejection_reason": "Insurer adjustment",
                }
            ]
        },
        format="json",
    )
    assert reviewed.status_code == 200, reviewed.data
    assert reviewed.data["lines"][0]["approved_amount_rial"] == 800
    assert reviewed.data["lines"][0]["reviews"][0]["rejection_reason"] == "Insurer adjustment"

    receipt = client.post(
        "/api/v1/insurance/receipts/",
        {
            "insurer_id": str(insurer.pk),
            "receipt_number": "API-BANK-001",
            "received_date": "2026-12-02",
            "amount_rial": 300,
            "allocations": [{"claim_line_id": line["id"], "amount_rial": 300}],
        },
        format="json",
    )
    assert receipt.status_code == 201, receipt.data
    assert receipt.data["allocated_amount_rial"] == 300
    assert receipt.data["unallocated_amount_rial"] == 0
    assert receipt.data["allocations"][0]["claim_batch_number"] == created.data["batch_number"]


@pytest.mark.django_db
def test_claim_uses_saved_replacement_service_without_changing_actual_treatment() -> None:
    actor = _actor()
    insurer, referral, patient = _referral(actor)
    item = _completed_item(actor, referral, patient)
    TreatmentItem.objects.filter(pk=item.pk).update(
        treatment_price_snapshot=Decimal("10000.00"),
        insurance_share=Decimal("7200.00"),
        patient_share=Decimal("2800.00"),
        insurance_alternative_tariff_snapshot={
            "code": "INS-EQUIV-08",
            "description": "Equivalent insured service",
            "price_rial": 8000,
        },
    )
    batch = create_claim_batch(
        values={"insurer_id": insurer.pk, "referral_ids": [referral.pk]},
        actor=actor,
    )
    line = batch.lines.get()
    assert line.service_snapshot["treatment_code"] == "REST-01"
    assert line.service_snapshot["claim_service_code"] == "INS-EQUIV-08"
    assert line.service_snapshot["claim_service_name"] == "Equivalent insured service"
    assert line.service_snapshot["claim_service_price_rial"] == "8000"
    assert line.claimed_amount_rial == 7200
    item.refresh_from_db()
    assert item.treatment_code_snapshot == "REST-01"
    assert item.patient_share == Decimal("2800.00")


@pytest.mark.django_db
def test_reception_cannot_read_insurer_claims_even_with_second_role() -> None:
    from dr_saadat.apps.identity.models import PermissionCode, Role

    actor = _actor()
    insurer, referral, patient = _referral(actor)
    _completed_item(actor, referral, patient)
    batch = create_claim_batch(
        values={"insurer_id": insurer.pk, "referral_ids": [referral.pk]},
        actor=actor,
    )
    user = User.objects.create_user(
        username="reception-claim-test", password="Strong-test-password-123"
    )
    profile = IdentityProfile.objects.create(user=user)
    reception, _ = Role.objects.get_or_create(code="receptionist", defaults={"name": "Reception"})
    extra = Role.objects.create(code="claim_extra", name="Additional claim permissions")
    extra.permissions.add(
        *PermissionCode.objects.filter(
            code__in=(
                "patients.read",
                "insurance.claims.read",
                "insurance.claims.create",
                "insurance.claims.review",
                "insurance.receipts.read",
                "insurance.receipts.create",
                "insurance.referrals.submit",
                "insurance.referrals.revert",
            )
        )
    )
    profile.roles.add(reception, extra)
    client = APIClient()
    client.force_authenticate(user=user)
    base = "/api/v1/insurance/"
    assert client.get(base + "claims/batches/").status_code == 403
    assert client.get(base + f"claims/batches/{batch.pk}/").status_code == 403
    assert client.post(base + "claims/batches/", {}, format="json").status_code == 403
    assert (
        client.post(base + f"claims/batches/{batch.pk}/review/", {}, format="json").status_code
        == 403
    )
    assert client.get(base + "receipts/").status_code == 403
    assert client.post(base + "receipts/", {}, format="json").status_code == 403
    assert (
        client.post(base + f"referrals/{referral.pk}/revert/", {}, format="json").status_code == 403
    )
