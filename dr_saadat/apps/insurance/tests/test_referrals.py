"""Regression tests for patient insurance referral workflows."""

from datetime import date, datetime, time, timedelta
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.insurance.models import (
    InsuranceContract,
    InsuranceReferral,
    Insurer,
)
from dr_saadat.apps.patients.models import Patient

User = get_user_model()


def _client(*permissions: str) -> tuple[Any, APIClient]:
    count = User.objects.count() + 1
    user = User.objects.create_user(
        username=f"insurance-referral-user-{count}",
        password="Strong-test-password-123",
    )
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(
        code=f"insurance_referral_role_{count}",
        name="Insurance referral test role",
    )
    role.permissions.set(PermissionCode.objects.filter(code__in=permissions))
    profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    return user, client


def _patient(actor: Any) -> Patient:
    count = Patient.objects.count() + 1
    return Patient.objects.create(
        file_number=f"{count:08d}",
        alternate_identifier=f"INS-REF-{count}",
        first_name="Nima",
        last_name=f"Referral patient {count}",
        created_by=actor,
        updated_by=actor,
    )


def _contract(actor: Any, *, valid_to: date | None = None) -> InsuranceContract:
    count = Insurer.objects.count() + 1
    insurer = Insurer.objects.create(
        code=f"INS-REF-{count}",
        name=f"Insurance referral test insurer {count}",
        created_by=actor,
        updated_by=actor,
    )
    today = timezone.localdate()
    return InsuranceContract.objects.create(
        insurer=insurer,
        contract_number=f"INS-REF-CTR-{count}",
        name="Insurance referral test contract",
        valid_from=today - timedelta(days=1),
        valid_to=valid_to or today + timedelta(days=365),
        status=InsuranceContract.Status.ACTIVE,
        created_by=actor,
        updated_by=actor,
    )


def _referral(actor: Any, patient: Patient, contract: InsuranceContract) -> InsuranceReferral:
    return InsuranceReferral.objects.create(
        patient_id=patient.pk,
        contract=contract,
        referral_number=f"REF-{InsuranceReferral.objects.count() + 1}",
        policy_number="POLICY-REF",
        cap_amount_rial=1_000_000,
        franchise_percent="20.00",
        created_by=actor,
    )


@pytest.mark.django_db
def test_referral_api_create_read_and_patient_permissions_are_independent() -> None:
    owner, _ = _client()
    patient = _patient(owner)
    contract = _contract(owner)
    payload = {
        "patient_id": str(patient.pk),
        "contract_id": str(contract.pk),
        "referral_number": "REF-API-001",
        "policy_number": "POLICY-API-001",
        "cap_amount_rial": 2_500_000,
        "franchise_percent": "17.50",
    }

    denied_user, denied = _client("patients.read")
    assert denied.get("/api/v1/insurance/referrals/").status_code == 403
    denied_create = denied.post("/api/v1/insurance/referrals/", payload, format="json")
    assert denied_create.status_code == 403

    creator_user, creator = _client("patients.read", "insurance.referrals.create")
    created = creator.post("/api/v1/insurance/referrals/", payload, format="json")
    assert created.status_code == 201, created.data
    referral_id = created.data["id"]
    assert created.data["cap_amount_rial"] == 2_500_000
    assert created.data["franchise_percent"] == "17.50"
    assert contract.valid_to is not None
    assert created.data["expiry_date"] == contract.valid_to.isoformat()
    assert created.data["remaining_cap_rial"] == 2_500_000
    assert AuditEvent.objects.filter(
        module="insurance",
        action="insurance.referral.created",
        object_id=referral_id,
    ).exists()

    duplicate = creator.post(
        "/api/v1/insurance/referrals/",
        {**payload, "referral_number": "REF-API-001"},
        format="json",
    )
    assert duplicate.status_code == 409

    reader_user, reader = _client("patients.read", "insurance.referrals.read")
    listed = reader.get("/api/v1/insurance/referrals/")
    detail = reader.get(f"/api/v1/insurance/referrals/{referral_id}/")
    create_denied = reader.post(
        "/api/v1/insurance/referrals/",
        {**payload, "referral_number": "REF-API-002"},
        format="json",
    )
    assert listed.status_code == 200
    assert listed.data[0]["id"] == referral_id
    assert detail.status_code == 200
    assert create_denied.status_code == 403
    assert denied_user.pk != creator_user.pk
    assert creator_user.pk != reader_user.pk


@pytest.mark.django_db
def test_referral_alerts_use_exact_thresholds_and_are_hidden_after_submission() -> None:
    actor, _ = _client()
    patient = _patient(actor)
    today = timezone.localdate()
    contract = _contract(actor, valid_to=today + timedelta(days=10))
    referral = _referral(actor, patient, contract)

    referral.created_at = timezone.make_aware(
        datetime.combine(today - timedelta(days=19), time(hour=12))
    )
    referral.save(update_fields=("created_at",))
    assert referral.alerts(today) == ["contract_ends_within_10_days"]

    referral.created_at = timezone.make_aware(
        datetime.combine(today - timedelta(days=20), time(hour=12))
    )
    referral.save(update_fields=("created_at",))
    assert referral.alerts(today) == [
        "created_20_days",
        "contract_ends_within_10_days",
    ]

    referral.expires_at = today + timedelta(days=11)
    referral.save(update_fields=("expires_at",))
    assert referral.alerts(today) == ["created_20_days"]

    referral.sent_at = timezone.now()
    referral.sent_by = actor
    referral.save(update_fields=("sent_at", "sent_by"))
    assert referral.alerts(today) == []


@pytest.mark.django_db
def test_referral_submit_revert_history_and_permissions_are_enforced() -> None:
    actor, _ = _client()
    patient = _patient(actor)
    contract = _contract(actor)
    referral = _referral(actor, patient, contract)

    reader_user, reader = _client("patients.read", "insurance.referrals.read")
    history_url = f"/api/v1/insurance/referrals/{referral.pk}/history/"
    submit_url = f"/api/v1/insurance/referrals/{referral.pk}/submit/"
    assert reader.get(history_url).status_code == 200
    assert reader.post(submit_url).status_code == 403

    submitter_user, submitter = _client("patients.read", "insurance.referrals.submit")
    submitted = submitter.post(
        f"/api/v1/insurance/referrals/{referral.pk}/submit/",
        {"note": "Submitted to insurer"},
        format="json",
    )
    assert submitted.status_code == 200
    assert submitted.data["is_sent"] is True
    assert submitted.data["alerts"] == []

    reverter_user, reverter = _client("patients.read", "insurance.referrals.revert")
    reverted = reverter.post(
        f"/api/v1/insurance/referrals/{referral.pk}/revert/",
        {"note": "Returned by insurer"},
        format="json",
    )
    assert reverted.status_code == 200
    assert reverted.data["is_sent"] is False

    history = reader.get(f"/api/v1/insurance/referrals/{referral.pk}/history/")
    assert history.status_code == 200
    assert [entry["action"] for entry in history.data] == ["sent", "reverted"]
    assert [entry["changed_by_id"] for entry in history.data] == [
        submitter_user.pk,
        reverter_user.pk,
    ]
    assert AuditEvent.objects.filter(
        module="insurance",
        action="insurance.referral.submitted",
        object_id=str(referral.pk),
    ).exists()
    assert AuditEvent.objects.filter(
        module="insurance",
        action="insurance.referral.submission_reverted",
        object_id=str(referral.pk),
    ).exists()
    assert actor.pk != reader_user.pk


@pytest.mark.django_db
def test_referral_can_be_created_directly_for_insurer_with_personal_expiry() -> None:
    actor, _ = _client()
    patient = _patient(actor)
    insurer = Insurer.objects.create(
        code="INS-REF-DIRECT",
        name="Direct insurer referral",
        created_by=actor,
        updated_by=actor,
    )
    creator_user, creator = _client(
        "patients.read",
        "insurance.referrals.create",
    )
    expiry = timezone.localdate() + timedelta(days=90)
    created = creator.post(
        "/api/v1/insurance/referrals/",
        {
            "patient_id": str(patient.pk),
            "insurer_id": str(insurer.pk),
            "expires_at": expiry.isoformat(),
            "referral_number": "REF-DIRECT-001",
            "cap_amount_rial": 3_000_000,
            "franchise_percent": "15.00",
        },
        format="json",
    )

    assert created.status_code == 201, created.data
    assert created.data["contract_id"] is None
    assert created.data["insurer_id"] == str(insurer.pk)
    assert created.data["insurer_name"] == insurer.name
    assert created.data["expires_at"] == expiry.isoformat()
    assert created.data["expiry_date"] == expiry.isoformat()
    assert InsuranceReferral.objects.filter(
        insurer=insurer,
        patient_id=patient.pk,
        expires_at=expiry,
    ).exists()
    assert creator_user.pk != actor.pk

    duplicate = creator.post(
        "/api/v1/insurance/referrals/",
        {
            "patient_id": str(patient.pk),
            "insurer_id": str(insurer.pk),
            "expires_at": expiry.isoformat(),
            "referral_number": "REF-DIRECT-001",
            "cap_amount_rial": 3_000_000,
            "franchise_percent": "15.00",
        },
        format="json",
    )
    assert duplicate.status_code == 409


@pytest.mark.django_db
def test_referral_selection_print_scope_and_versioned_terms() -> None:
    from dr_saadat.apps.clinic.models import ClinicProfile, Installation

    actor, client = _client(
        "patients.read",
        "insurance.referrals.read",
        "insurance.referrals.update",
        "insurance.referrals.print",
    )
    patient = _patient(actor)
    other = _patient(actor)
    contract = _contract(actor)
    original = _referral(actor, patient, contract)
    latest = _referral(actor, patient, contract)
    base = "/api/v1/insurance/referrals/"
    rows = client.get(
        base, {key: str(value) for key, value in ({"patient_id": patient.pk}).items()}
    ).data
    assert [r["id"] for r in rows if r["available_for_service"]] == [str(latest.pk)]
    expired = _referral(actor, patient, contract)
    today = timezone.localdate()
    directory = "/api/v1/patients/"
    for updates in (
        {"expires_at": today - timedelta(days=1), "issued_on": None, "sent_at": None},
        {
            "expires_at": today + timedelta(days=2),
            "issued_on": today + timedelta(days=1),
            "sent_at": None,
        },
        {
            "expires_at": today + timedelta(days=2),
            "issued_on": today,
            "sent_at": timezone.now(),
            "sent_by": actor,
        },
    ):
        InsuranceReferral.objects.filter(pk=expired.pk).update(**updates)
        rows = client.get(
            base, {key: str(value) for key, value in ({"patient_id": patient.pk}).items()}
        ).data
        assert len(rows) == 3 and not any(row["available_for_service"] for row in rows)
        directory_row = client.get(directory, {"q": patient.alternate_identifier}).data["results"][
            0
        ]
        assert directory_row.get("insurer_name") is None
    InsuranceReferral.objects.filter(pk=expired.pk).update(
        issued_on=today,
        expires_at=today,
        sent_at=None,
        sent_by=None,
    )
    assert [
        row["id"]
        for row in client.get(
            base, {key: str(value) for key, value in ({"patient_id": patient.pk}).items()}
        ).data
        if row["available_for_service"]
    ] == [str(expired.pk)]
    assert (
        client.get(directory, {"q": patient.alternate_identifier}).data["results"][0][
            "insurer_name"
        ]
        == contract.insurer.name
    )
    path = base + str(latest.pk) + "/"
    terms = {"updated_at": client.get(path).data["updated_at"], "franchise_percent": "23.25"}
    _, viewer = _client("patients.read", "insurance.referrals.read")
    assert viewer.patch(path, terms, format="json").status_code == 403
    assert client.patch(path, terms, format="json").status_code == 200
    assert client.patch(path, terms, format="json").status_code == 409
    original.refresh_from_db()
    assert int(original.franchise_percent) == 20
    installation, _ = Installation.objects.get_or_create(singleton_key=1)
    ClinicProfile.objects.get_or_create(installation=installation, defaults={"name": "Test"})
    params = {"kind": "referral", "id": latest.pk}
    page = f"/api/v1/patients/{patient.pk}/print/"
    assert viewer.get(page, {key: str(value) for key, value in (params).items()}).status_code == 403
    assert client.get(page, {key: str(value) for key, value in (params).items()}).status_code == 200
    assert (
        client.get(
            f"/api/v1/patients/{other.pk}/print/",
            {key: str(value) for key, value in (params).items()},
        ).status_code
        == 404
    )
