"""Integration coverage for queue eligibility and batch race checks."""

from datetime import date

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.insurance.application.claims import create_claim_batch
from dr_saadat.apps.insurance.models import InsuranceClaimBatch, InsuranceReferral
from dr_saadat.apps.insurance.tests.test_claims import _actor, _completed_item, _referral
from dr_saadat.apps.treatments.models import TreatmentItem


@pytest.mark.django_db
def test_queue_groups_exact_referrals_and_submits_only_new_services_atomically() -> None:
    actor = _actor()
    insurer, referral, patient = _referral(actor)
    patient.physical_pre_treatment_photo_received = True
    patient.physical_cbct_received = True
    patient.save(update_fields=["physical_pre_treatment_photo_received", "physical_cbct_received"])
    InsuranceReferral.objects.filter(pk=referral.pk).update(issued_on=date(2026, 12, 1))
    _completed_item(actor, referral, patient)
    create_claim_batch(
        values={"insurer_id": insurer.pk, "referral_ids": [referral.pk]}, actor=actor
    )
    new = _completed_item(actor, referral, patient)
    pending = InsuranceReferral.objects.create(
        insurer=insurer,
        patient_id=patient.pk,
        referral_number="PENDING",
        cap_amount_rial=2000,
        franchise_percent=10,
        created_by=actor,
    )
    _completed_item(actor, pending, patient)
    other = InsuranceReferral.objects.create(
        insurer=insurer,
        patient_id=patient.pk,
        referral_number="SECOND",
        cap_amount_rial=2000,
        franchise_percent=10,
        created_by=actor,
        sent_at=timezone.now(),
        sent_by=actor,
    )
    other_item = _completed_item(actor, other, patient)
    incomplete = _completed_item(actor, other, patient)
    TreatmentItem.objects.filter(pk=incomplete.pk).update(status=TreatmentItem.Status.PLANNED)
    excluded_insurer, excluded_referral, excluded_patient = _referral(actor)
    _completed_item(actor, excluded_referral, excluded_patient)
    assert excluded_insurer.pk != insurer.pk
    client = APIClient()
    client.force_authenticate(user=actor)
    url = "/api/v1/insurance/claims/queue/"
    query: dict[str, str | int] = {"insurer_id": str(insurer.pk), "page_size": 1}
    assert client.get(url).status_code == 400
    first = client.get(url, query)
    assert first.status_code == 200
    assert first.data["count"] == 2
    assert first.data["results"] == [
        {
            "referral_id": str(referral.pk),
            "referral_number": referral.referral_number,
            "referral_issued_on": date(2026, 12, 1),
            "patient_physical_receipt": {"before": True, "after": False, "cbct": True},
            "patient": {
                "full_name": f"{patient.first_name} {patient.last_name}",
                "file_number": patient.file_number,
            },
            "service_count": 1,
            "claimed_amount_rial": "900.00",
        }
    ]
    second = client.get(url, {**query, "page": 2})
    assert second.data["results"][0]["referral_id"] == str(other.pk)
    assert second.data["results"][0]["service_count"] == 1
    assert client.get(url, {**query, "q": "Test Claim"}).data["count"] == 2
    exact = client.get(url, {**query, "q": "SECOND"})
    assert exact.data["count"] == 1
    assert exact.data["results"][0]["referral_id"] == str(other.pk)
    batch_url = "/api/v1/insurance/claims/batches/"
    post = {"insurer_id": str(insurer.pk), "referral_ids": [str(referral.pk), str(other.pk)]}
    assert client.post(batch_url, post, format="json").status_code == 409
    created = client.post(batch_url, {**post, "unclaimed_only": True}, format="json")
    assert created.status_code == 201, created.data
    batch = InsuranceClaimBatch.objects.get(pk=created.data["id"])
    assert set(batch.lines.values_list("treatment_item_id", flat=True)) == {new.pk, other_item.pk}
    assert (
        batch.lines.get(treatment_item_id=new.pk).service_snapshot["patient_share_rial"] == "100.00"
    )
    assert client.get(url, query).data["count"] == 0
    assert (
        client.post(batch_url, {**post, "unclaimed_only": True}, format="json").status_code == 409
    )
    assert InsuranceClaimBatch.objects.count() == 2


@pytest.mark.django_db
def test_queue_requires_claim_and_patient_read_and_excludes_reception() -> None:
    insurer, _, _ = _referral(_actor())
    user = get_user_model().objects.create_user(username="queue-reader")
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(code="queue_reader", name="Queue reader")
    profile.roles.add(role)
    client = APIClient()
    url = "/api/v1/insurance/claims/queue/"
    params = {"insurer_id": str(insurer.pk)}
    for grant in ("insurance.claims.read", "patients.read"):
        client.force_authenticate(user=get_user_model().objects.get(pk=user.pk))
        assert client.get(url, params).status_code == 403
        role.permissions.add(PermissionCode.objects.get(code=grant))
    client.force_authenticate(user=get_user_model().objects.get(pk=user.pk))
    assert client.get(url, params).status_code == 200
    reception, _ = Role.objects.get_or_create(code="receptionist", defaults={"name": "Reception"})
    profile.roles.add(reception)
    client.force_authenticate(user=get_user_model().objects.get(pk=user.pk))
    assert client.get(url, params).status_code == 403
