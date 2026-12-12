"""Contract tests for the paginated management debt register."""

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from dr_saadat.apps.finance.models import PatientAccount
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.patients.models import Patient

URL = "/api/v1/finance/reports/debtors/"


@pytest.mark.django_db
def test_debtors_orders_and_paginates_positive_balances_only() -> None:
    actor = get_user_model().objects.create_superuser(
        username="debtor-manager", email="debt@example.test"
    )
    IdentityProfile.objects.create(user=actor)
    ids = []
    for index, value in enumerate([20_001, 50_002, -100, 0], start=1):
        person = Patient.objects.create(
            file_number=str(index),
            alternate_identifier=f"DEBT-{index}",
            first_name="F",
            last_name="L",
            created_by=actor,
            updated_by=actor,
        )
        PatientAccount.objects.create(patient=person, balance_rial=value)
        ids.append(person.pk)
    client = APIClient()
    client.force_authenticate(actor)
    first = client.get(URL, {"page_size": 1})
    assert first.status_code == 200, first.data
    assert first.data["count"] == 2
    assert first.data["next"]
    assert first.data["results"][0]["patient_id"] == ids[1]
    assert first.data["results"][0]["ordinary_debt_rial"] == 50_002
    second = client.get(URL, {"page_size": 1, "page": 2})
    assert second.data["results"][0]["patient_id"] == ids[0]
    assert client.get(URL, {"bogus": "yes"}).status_code == 400


@pytest.mark.django_db
def test_debtors_does_not_allow_reception_even_with_extra_grants() -> None:
    user = get_user_model().objects.create_user(username="debtor-reception")
    profile = IdentityProfile.objects.create(user=user)
    reception, _ = Role.objects.get_or_create(code="receptionist", defaults={"name": "Reception"})
    report, _ = Role.objects.get_or_create(
        code="debtor_report_test", defaults={"name": "Report Test"}
    )
    report.permissions.add(
        *PermissionCode.objects.filter(code__in=["finance.reports", "patients.read"])
    )
    profile.roles.add(reception, report)
    client = APIClient()
    client.force_authenticate(user)
    assert client.get(URL).status_code == 403
