"""Regression tests for insurer claim batches and append-only reviews."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.db import close_old_connections
from django.utils import timezone
from rest_framework.test import APIClient

from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.insurance.models import (
    InsuranceClaim,
    InsuranceClaimBatch,
    InsuranceReferral,
    InsuranceTariffItem,
    InsuranceTariffVersion,
    Insurer,
)
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.treatments.models import (
    Tooth,
    TreatmentItem,
    TreatmentItemTooth,
    TreatmentSession,
)

User = get_user_model()

CLAIM_PERMISSIONS = (
    "patients.read",
    "insurance.claims.read",
    "insurance.claims.create",
    "insurance.claims.review",
)


def _client(*permissions: str) -> tuple[Any, APIClient]:
    count = User.objects.count() + 1
    user = User.objects.create_user(
        username=f"insurance-claim-user-{count}",
        password="Strong-test-password-123",
    )
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(
        code=f"insurance_claim_role_{count}",
        name="Insurance claim test role",
    )
    role.permissions.set(PermissionCode.objects.filter(code__in=permissions))
    profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    return user, client


def _insurer(actor: Any, suffix: str) -> Insurer:
    return Insurer.objects.create(
        code=f"INS-CLAIM-{suffix}",
        name=f"Insurance claim insurer {suffix}",
        created_by=actor,
        updated_by=actor,
    )


def _patient(actor: Any, suffix: str) -> Patient:
    return Patient.objects.create(
        file_number=f"{Patient.objects.count() + 1:08d}",
        alternate_identifier=f"INS-CLAIM-{suffix}",
        first_name="Synthetic",
        last_name=f"Claim patient {suffix}",
        created_by=actor,
        updated_by=actor,
    )


def _completed_item(
    actor: Any,
    patient: Patient,
    insurer: Insurer,
    *,
    suffix: str,
    insurance_only: bool = False,
    status: str = TreatmentItem.Status.COMPLETED,
) -> TreatmentItem:
    referral = InsuranceReferral.objects.create(
        patient_id=patient.pk,
        insurer=insurer,
        referral_number=f"REF-{suffix}",
        cap_amount_rial=10_000,
        franchise_percent=Decimal("20.00"),
        expires_at=timezone.localdate() + timedelta(days=30),
        sent_at=timezone.now(),
        sent_by=actor,
        created_by=actor,
    )
    session = TreatmentSession.objects.create(
        session_number=f"TS-{TreatmentSession.objects.count() + 1:06d}",
        patient_id=patient.pk,
        session_date=timezone.localdate(),
        created_by=actor,
        updated_by=actor,
    )
    return TreatmentItem.objects.create(
        session=session,
        treatment_name_snapshot="Synthetic dental service",
        treatment_code_snapshot="DENT-001",
        treatment_price_snapshot=Decimal("1000.00"),
        insurance_referral=referral,
        insurance_letter_snapshot={"referral_number": referral.referral_number},
        insurance_only=insurance_only,
        insurance_only_waiver_amount=Decimal("200.00") if insurance_only else Decimal("0.00"),
        doctor_id=uuid4(),
        insurance_share=Decimal("800.00"),
        patient_share=Decimal("0.00") if insurance_only else Decimal("200.00"),
        status=status,
        created_by=actor,
        updated_by=actor,
    )


def _batch_payload(insurer: Insurer, item_ids: list[Any], *, key: Any = None) -> dict[str, Any]:
    return {
        "insurer_id": str(insurer.pk),
        "submitted_on": timezone.localdate().isoformat(),
        "treatment_item_ids": [str(item_id) for item_id in item_ids],
        "idempotency_key": str(key or uuid4()),
        "notes": "Synthetic claim submission",
    }


@pytest.mark.django_db
def test_claim_batch_snapshots_insurer_share_and_excludes_mode_d_waiver() -> None:
    actor, client = _client(*CLAIM_PERMISSIONS)
    insurer = _insurer(actor, "MODED")
    patient = _patient(actor, "MODED")
    item = _completed_item(actor, patient, insurer, suffix="MODED", insurance_only=True)
    tooth, _ = Tooth.objects.get_or_create(
        fdi_code="11",
        defaults={
            "dentition": Tooth.Dentition.PERMANENT,
            "quadrant": Tooth.Quadrant.UPPER_RIGHT,
            "position": 1,
        },
    )
    TreatmentItemTooth.objects.create(
        treatment_item=item,
        tooth=tooth,
        surface_code=TreatmentItemTooth.Surface.MESIAL,
        created_by=actor,
    )
    payload = _batch_payload(insurer, [item.pk])

    created = client.post("/api/v1/insurance/claims/batches/", payload, format="json")
    assert created.status_code == 201, created.data
    assert created.data["batch_number"] == "CLM-000001"
    assert created.data["created_by_id"] == actor.pk
    assert len(created.data["claims"]) == 1
    claim_data = created.data["claims"][0]
    assert claim_data["claimed_amount_rial"] == "800.00"
    assert claim_data["insurance_only"] is True
    assert claim_data["treatment_name_snapshot"] == item.treatment_name_snapshot
    assert item.insurance_only_waiver_amount == Decimal("200.00")
    claim = InsuranceClaim.objects.get(pk=claim_data["id"])
    assert claim.claimed_amount_rial == item.insurance_share
    assert claim.tooth_details_snapshot == [
        {"fdi_code": "11", "surface_code": "M"}
    ]
    assert claim.insurance_service_snapshot == {
        "code": "DENT-001",
        "description": "Synthetic dental service",
        "price_rial": "1000.00",
    }
    assert claim.claimed_amount_rial != item.insurance_share + item.insurance_only_waiver_amount
    assert AuditEvent.objects.filter(
        module="insurance",
        action="insurance.claim_batch.created",
        object_id=created.data["id"],
    ).exists()

    replay = client.post("/api/v1/insurance/claims/batches/", payload, format="json")
    assert replay.status_code == 200
    assert replay.data["id"] == created.data["id"]
    assert InsuranceClaimBatch.objects.count() == 1
    assert InsuranceClaim.objects.count() == 1

    second_item = _completed_item(
        actor, patient, insurer, suffix="MODED-SECOND"
    )
    second_batch = client.post(
        "/api/v1/insurance/claims/batches/",
        _batch_payload(insurer, [second_item.pk]),
        format="json",
    )
    assert second_batch.status_code == 201, second_batch.data
    assert second_batch.data["batch_number"] == "CLM-000002"


@pytest.mark.django_db
def test_claim_batch_is_atomic_and_rejects_uncompleted_or_cross_insurer_items() -> None:
    actor, client = _client(*CLAIM_PERMISSIONS)
    insurer = _insurer(actor, "ATOMIC")
    other_insurer = _insurer(actor, "OTHER")
    patient = _patient(actor, "ATOMIC")
    completed = _completed_item(actor, patient, insurer, suffix="ATOMIC-1")
    planned = _completed_item(
        actor,
        patient,
        insurer,
        suffix="ATOMIC-2",
        status=TreatmentItem.Status.PLANNED,
    )

    invalid = client.post(
        "/api/v1/insurance/claims/batches/",
        _batch_payload(insurer, [completed.pk, planned.pk]),
        format="json",
    )
    assert invalid.status_code == 400
    assert InsuranceClaimBatch.objects.count() == 0
    assert InsuranceClaim.objects.count() == 0

    wrong_insurer = client.post(
        "/api/v1/insurance/claims/batches/",
        _batch_payload(other_insurer, [completed.pk]),
        format="json",
    )
    assert wrong_insurer.status_code == 400
    assert InsuranceClaimBatch.objects.count() == 0


@pytest.mark.django_db
def test_treatment_item_cannot_be_claimed_twice_and_idempotency_payload_is_bound() -> None:
    actor, client = _client(*CLAIM_PERMISSIONS)
    insurer = _insurer(actor, "DUP")
    patient = _patient(actor, "DUP")
    item = _completed_item(actor, patient, insurer, suffix="DUP")
    key = uuid4()
    payload = _batch_payload(insurer, [item.pk], key=key)

    first = client.post("/api/v1/insurance/claims/batches/", payload, format="json")
    assert first.status_code == 201, first.data

    changed_payload = {**payload, "notes": "Different payload"}
    conflict = client.post(
        "/api/v1/insurance/claims/batches/", changed_payload, format="json"
    )
    assert conflict.status_code == 409

    duplicate_claim = client.post(
        "/api/v1/insurance/claims/batches/",
        _batch_payload(insurer, [item.pk]),
        format="json",
    )
    assert duplicate_claim.status_code == 409
    assert InsuranceClaimBatch.objects.count() == 1
    assert InsuranceClaim.objects.count() == 1


@pytest.mark.django_db
def test_claim_review_accumulates_partial_decisions_and_rejects_over_allocation() -> None:
    actor, client = _client(*CLAIM_PERMISSIONS)
    insurer = _insurer(actor, "REVIEW")
    patient = _patient(actor, "REVIEW")
    item = _completed_item(actor, patient, insurer, suffix="REVIEW")
    batch_response = client.post(
        "/api/v1/insurance/claims/batches/",
        _batch_payload(insurer, [item.pk]),
        format="json",
    )
    claim_id = batch_response.data["claims"][0]["id"]
    review_url = f"/api/v1/insurance/claims/{claim_id}/reviews/"
    _, reader_only = _client("patients.read", "insurance.claims.read")
    denied_review = reader_only.post(
        review_url,
        {
            "accepted_amount_rial": "1.00",
            "rejected_amount_rial": "0.00",
            "reason": "No review permission.",
        },
        format="json",
    )
    assert denied_review.status_code == 403

    first = client.post(
        review_url,
        {
            "accepted_amount_rial": "300.00",
            "rejected_amount_rial": "100.00",
            "reason": "Partial approval; supporting document missing for balance.",
        },
        format="json",
    )
    assert first.status_code == 201, first.data
    assert first.data["accepted_amount_rial"] == "300.00"
    assert first.data["rejected_amount_rial"] == "100.00"
    assert first.data["remaining_amount_rial"] == "400.00"
    assert first.data["status"] == InsuranceClaim.Status.PARTIAL

    second = client.post(
        review_url,
        {
            "accepted_amount_rial": "400.00",
            "rejected_amount_rial": "0.00",
            "reason": "Remaining amount approved.",
        },
        format="json",
    )
    assert second.status_code == 201, second.data
    assert second.data["accepted_amount_rial"] == "700.00"
    assert second.data["rejected_amount_rial"] == "100.00"
    assert second.data["remaining_amount_rial"] == "0.00"
    assert second.data["status"] == InsuranceClaim.Status.PARTIAL
    assert second.data["reviews"][0]["review_number"] == 1
    assert second.data["reviews"][1]["review_number"] == 2

    over_allocation = client.post(
        review_url,
        {
            "accepted_amount_rial": "0.01",
            "rejected_amount_rial": "0.00",
            "reason": "Must not exceed the claim.",
        },
        format="json",
    )
    assert over_allocation.status_code == 409
    claim = InsuranceClaim.objects.get(pk=claim_id)
    assert claim.accepted_amount_rial == Decimal("700.00")
    assert claim.rejected_amount_rial == Decimal("100.00")
    assert claim.reviews.count() == 2
    first_review = claim.reviews.first()
    assert first_review is not None
    first_review.reason = "Attempted edit"
    with pytest.raises(ValueError, match="append-only"):
        first_review.save()
    with pytest.raises(ValueError, match="append-only"):
        first_review.delete()
    assert claim.reviews.count() == 2
    assert AuditEvent.objects.filter(
        module="insurance",
        action="insurance.claim.reviewed",
        object_id=claim_id,
    ).count() == 2


@pytest.mark.django_db
def test_claim_creation_and_review_require_independent_permissions() -> None:
    actor, _ = _client()
    insurer = _insurer(actor, "PERM")
    patient = _patient(actor, "PERM")
    item = _completed_item(actor, patient, insurer, suffix="PERM")
    _, read_only = _client("patients.read", "insurance.claims.read")
    denied_create = read_only.post(
        "/api/v1/insurance/claims/batches/",
        _batch_payload(insurer, [item.pk]),
        format="json",
    )
    assert denied_create.status_code == 403

    creator, create_only = _client("patients.read", "insurance.claims.create")
    denied_without_read = create_only.post(
        "/api/v1/insurance/claims/batches/",
        _batch_payload(insurer, [item.pk]),
        format="json",
    )
    assert denied_without_read.status_code == 403
    assert InsuranceClaimBatch.objects.count() == 0
    assert actor.pk != creator.pk



@pytest.mark.django_db
def test_claim_snapshot_is_immutable_and_referral_must_cover_treatment_date() -> None:
    actor, client = _client(*CLAIM_PERMISSIONS)
    insurer = _insurer(actor, "SNAPSHOT")
    patient = _patient(actor, "SNAPSHOT")
    item = _completed_item(actor, patient, insurer, suffix="SNAPSHOT")
    created = client.post(
        "/api/v1/insurance/claims/batches/",
        _batch_payload(insurer, [item.pk]),
        format="json",
    )
    assert created.status_code == 201, created.data
    claim_id = created.data["claims"][0]["id"]

    item.treatment_name_snapshot = "Changed after submission"
    item.treatment_price_snapshot = Decimal("1200.00")
    item.insurance_share = Decimal("1000.00")
    item.save(
        update_fields=(
            "treatment_name_snapshot",
            "treatment_price_snapshot",
            "insurance_share",
        )
    )
    claim = InsuranceClaim.objects.get(pk=claim_id)
    claim.treatment_name_snapshot = "Tampered claim snapshot"
    with pytest.raises(ValueError, match="snapshots are immutable"):
        claim.save()
    with pytest.raises(ValueError, match="snapshots are immutable"):
        claim.delete()
    claim.refresh_from_db()
    batch_record = InsuranceClaimBatch.objects.get(pk=created.data["id"])
    batch_record.notes = "Tampered batch"
    with pytest.raises(ValueError, match="batches are immutable"):
        batch_record.save()
    with pytest.raises(ValueError, match="batches are immutable"):
        batch_record.delete()
    assert claim.treatment_name_snapshot == "Synthetic dental service"
    assert claim.treatment_price_snapshot == Decimal("1000.00")
    assert claim.claimed_amount_rial == Decimal("800.00")

    expired_item = _completed_item(
        actor, patient, insurer, suffix="SNAPSHOT-EXPIRED"
    )
    expired_item.insurance_referral.expires_at = (
        expired_item.session.session_date - timedelta(days=1)
    )
    expired_item.insurance_referral.save(update_fields=("expires_at",))
    rejected = client.post(
        "/api/v1/insurance/claims/batches/",
        _batch_payload(insurer, [expired_item.pk]),
        format="json",
    )
    assert rejected.status_code == 400
    assert InsuranceClaimBatch.objects.count() == 1
    assert InsuranceClaim.objects.count() == 1



@pytest.mark.django_db(transaction=True)
def test_concurrent_batches_for_one_insurer_receive_distinct_numbers() -> None:
    actor, _ = _client(*CLAIM_PERMISSIONS)
    insurer = _insurer(actor, "CONCURRENT")
    first_patient = _patient(actor, "CONCURRENT-1")
    second_patient = _patient(actor, "CONCURRENT-2")
    first_item = _completed_item(
        actor, first_patient, insurer, suffix="CONCURRENT-1"
    )
    second_item = _completed_item(
        actor, second_patient, insurer, suffix="CONCURRENT-2"
    )

    payloads = [
        _batch_payload(insurer, [first_item.pk]),
        _batch_payload(insurer, [second_item.pk]),
    ]

    def submit(payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        close_old_connections()
        try:
            user = User.objects.get(pk=actor.pk)
            client = APIClient()
            client.force_authenticate(user=user)
            response = client.post(
                "/api/v1/insurance/claims/batches/",
                payload,
                format="json",
            )
            return response.status_code, response.data
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(submit, payloads))

    assert [result[0] for result in results] == [201, 201]
    assert sorted(result[1]["batch_number"] for result in results) == [
        "CLM-000001",
        "CLM-000002",
    ]
    assert InsuranceClaimBatch.objects.filter(insurer=insurer).count() == 2


@pytest.mark.django_db(transaction=True)
def test_concurrent_reviews_cannot_over_allocate_a_claim() -> None:
    actor, client = _client(*CLAIM_PERMISSIONS)
    insurer = _insurer(actor, "REVIEW-RACE")
    patient = _patient(actor, "REVIEW-RACE")
    item = _completed_item(actor, patient, insurer, suffix="REVIEW-RACE")
    batch = client.post(
        "/api/v1/insurance/claims/batches/",
        _batch_payload(insurer, [item.pk]),
        format="json",
    )
    assert batch.status_code == 201, batch.data
    claim_id = batch.data["claims"][0]["id"]
    review_url = f"/api/v1/insurance/claims/{claim_id}/reviews/"
    payload = {
        "accepted_amount_rial": "500.00",
        "rejected_amount_rial": "0.00",
        "reason": "Concurrent partial approval.",
    }

    def submit_review() -> int:
        close_old_connections()
        try:
            user = User.objects.get(pk=actor.pk)
            local_client = APIClient()
            local_client.force_authenticate(user=user)
            response = local_client.post(review_url, payload, format="json")
            return response.status_code
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = sorted(executor.map(lambda _: submit_review(), range(2)))

    assert statuses == [201, 409]
    claim = InsuranceClaim.objects.get(pk=claim_id)
    assert claim.accepted_amount_rial == Decimal("500.00")
    assert claim.rejected_amount_rial == Decimal("0.00")
    assert claim.reviews.count() == 1



@pytest.mark.django_db
def test_mode_c_claim_snapshots_selected_insurer_tariff_service() -> None:
    actor, client = _client(*CLAIM_PERMISSIONS)
    insurer = _insurer(actor, "MODEC")
    patient = _patient(actor, "MODEC")
    item = _completed_item(actor, patient, insurer, suffix="MODEC")
    version = InsuranceTariffVersion.objects.create(
        insurer=insurer,
        version_number=1,
        is_active=True,
        created_by=actor,
    )
    tariff_item = InsuranceTariffItem.objects.create(
        tariff_version=version,
        code="INS-001",
        description="Insurer-approved dental service",
        price_rial=1000,
    )
    item.insurance_alternative_tariff_item = tariff_item
    item.insurance_alternative_tariff_snapshot = {
        "id": str(tariff_item.pk),
        "tariff_version_id": str(version.pk),
        "version_number": version.version_number,
        "insurer_id": str(insurer.pk),
        "code": tariff_item.code,
        "description": tariff_item.description,
        "price_rial": tariff_item.price_rial,
    }
    item.save(
        update_fields=(
            "insurance_alternative_tariff_item",
            "insurance_alternative_tariff_snapshot",
        )
    )

    created = client.post(
        "/api/v1/insurance/claims/batches/",
        _batch_payload(insurer, [item.pk]),
        format="json",
    )
    assert created.status_code == 201, created.data
    claim_data = created.data["claims"][0]
    assert claim_data["treatment_code_snapshot"] == "DENT-001"
    assert claim_data["insurance_service_snapshot"] == {
        "id": str(tariff_item.pk),
        "tariff_version_id": str(version.pk),
        "version_number": 1,
        "insurer_id": str(insurer.pk),
        "code": "INS-001",
        "description": "Insurer-approved dental service",
        "price_rial": 1000,
    }



@pytest.mark.django_db
def test_mode_c_claim_rejects_tariff_service_owned_by_another_insurer() -> None:
    actor, client = _client(*CLAIM_PERMISSIONS)
    insurer = _insurer(actor, "MODEC-OWNER")
    other_insurer = _insurer(actor, "MODEC-FOREIGN")
    patient = _patient(actor, "MODEC-FOREIGN")
    item = _completed_item(actor, patient, insurer, suffix="MODEC-FOREIGN")
    version = InsuranceTariffVersion.objects.create(
        insurer=other_insurer,
        version_number=1,
        is_active=True,
        created_by=actor,
    )
    tariff_item = InsuranceTariffItem.objects.create(
        tariff_version=version,
        code="FOREIGN-001",
        description="Foreign insurer service",
        price_rial=1000,
    )
    item.insurance_alternative_tariff_item = tariff_item
    item.insurance_alternative_tariff_snapshot = {
        "id": str(tariff_item.pk),
        "tariff_version_id": str(version.pk),
        "version_number": version.version_number,
        "insurer_id": str(other_insurer.pk),
        "code": tariff_item.code,
        "description": tariff_item.description,
        "price_rial": tariff_item.price_rial,
    }
    item.save(
        update_fields=(
            "insurance_alternative_tariff_item",
            "insurance_alternative_tariff_snapshot",
        )
    )

    rejected = client.post(
        "/api/v1/insurance/claims/batches/",
        _batch_payload(insurer, [item.pk]),
        format="json",
    )
    assert rejected.status_code == 400
    assert InsuranceClaimBatch.objects.count() == 0
    assert InsuranceClaim.objects.count() == 0
