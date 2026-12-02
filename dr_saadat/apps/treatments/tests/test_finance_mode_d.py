"""Mode D treatment must never increase the patient's financial liability."""

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from dr_saadat.apps.finance.application.ledger import post_patient_entry
from dr_saadat.apps.finance.models import PatientAccount, PatientLedgerEntry
from dr_saadat.apps.identity.models import IdentityProfile
from dr_saadat.apps.insurance.models import (
    InsuranceReferral,
    Insurer,
    Tariff,
    TariffCategory,
    TariffVersion,
)
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.workforce.models import Doctor

User = get_user_model()


def _admin() -> tuple[Any, APIClient]:
    count = User.objects.count() + 1
    user = User.objects.create_superuser(
        username=f"mode-d-finance-{count}",
        email=f"mode-d-finance-{count}@example.test",
        password="Strong-test-password-123",
    )
    IdentityProfile.objects.create(user=user)
    client = APIClient()
    client.force_authenticate(user=user)
    return user, client


def _patient(actor: Any) -> Patient:
    count = Patient.objects.count() + 1
    return Patient.objects.create(
        file_number=f"{count:08d}",
        alternate_identifier=f"MODE-D-FINANCE-{count}",
        first_name="Insurance",
        last_name=f"Only patient {count}",
        created_by=actor,
        updated_by=actor,
    )


@pytest.mark.django_db
def test_mode_d_treatment_does_not_increase_patient_ledger_or_account_balance() -> None:
    actor, client = _admin()
    patient = _patient(actor)
    doctor_count = Doctor.objects.count() + 1
    doctor = Doctor.objects.create(
        first_name="Mode",
        last_name=f"D Doctor {doctor_count}",
        is_active=True,
        created_by=actor,
        updated_by=actor,
    )
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=4_000,
        actor=actor,
        source_key="fin19:pre-existing-obligation",
    )
    account = PatientAccount.objects.get(patient=patient)
    starting_balance = account.balance_rial
    starting_entry_ids = set(
        PatientLedgerEntry.objects.filter(account=account).values_list("pk", flat=True)
    )

    insurer_count = Insurer.objects.count() + 1
    insurer = Insurer.objects.create(
        code=f"FIN19-INS-{insurer_count}",
        name=f"FIN-19 insurer {insurer_count}",
        created_by=actor,
        updated_by=actor,
    )
    referral = InsuranceReferral.objects.create(
        patient_id=patient.pk,
        insurer=insurer,
        referral_number=f"FIN19-REF-{insurer_count}",
        cap_amount_rial=10_000,
        franchise_percent=Decimal("20.00"),
        created_by=actor,
    )
    category = TariffCategory.objects.create(
        code=f"FIN19-CAT-{insurer_count}",
        name=f"FIN-19 category {insurer_count}",
        created_by=actor,
        updated_by=actor,
    )
    tariff = Tariff.objects.create(
        code=f"FIN19-TAR-{insurer_count}",
        name="Mode D covered service",
        category=category,
        created_by=actor,
        updated_by=actor,
    )
    TariffVersion.objects.create(
        tariff=tariff,
        version_number=1,
        price_rial=1_000,
        valid_from=date(2026, 1, 1),
        created_by=actor,
    )

    session = client.post(
        "/api/v1/treatments/sessions/",
        {"patient_id": str(patient.pk), "session_date": date(2026, 12, 2).isoformat()},
        format="json",
    )
    assert session.status_code == 201, session.data

    created = client.post(
        f"/api/v1/treatments/sessions/{session.data['id']}/items/",
        {
            "tariff_reference_id": str(tariff.pk),
            "insurance_referral_id": str(referral.pk),
            "insurance_only": True,
            "doctor_id": str(doctor.pk),
        },
        format="json",
    )
    assert created.status_code == 201, created.data
    assert created.data["insurance_only"] is True
    assert created.data["patient_share"] == "0.00"
    assert Decimal(created.data["insurance_only_waiver_amount"]) == Decimal("200.00")

    account.refresh_from_db()
    ending_entry_ids = set(
        PatientLedgerEntry.objects.filter(account=account).values_list("pk", flat=True)
    )
    assert account.balance_rial == starting_balance == 4_000
    assert ending_entry_ids == starting_entry_ids
