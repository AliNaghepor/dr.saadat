"""Cross-module deny-by-default permission matrix regression tests."""

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role

User = get_user_model()

# Exercise every currently implemented protected route with a valid HTTP method.
# The referenced objects deliberately do not need to exist: permission checks
# must reject the request before any object lookup or mutation is attempted.
PROTECTED_OPERATIONS = [
    ("GET", "/api/v1/patients/00000000-0000-4000-8000-000000000001/print/"),
    ("GET", "/api/v1/staff/payroll/statements/00000000-0000-4000-8000-000000000001/print/"),
    ("GET", "/api/v1/staff/payroll/doctor-commission/00000000-0000-4000-8000-000000000001/print/"),
    ("GET", "/api/v1/finance/reports/doctor-performance/"),
    ("GET", "/api/v1/finance/cashbox/"),
    ("GET", "/api/v1/finance/cashbox/movements/"),
    ("POST", "/api/v1/finance/cashbox/adjustments/"),
    ("GET", "/api/v1/finance/expenses/"),
    ("POST", "/api/v1/finance/expenses/"),
    ("POST", "/api/v1/finance/expenses/00000000-0000-4000-8000-000000000001/reversals/"),
    ("GET", "/api/v1/staff/payroll/statements/"),
    ("GET", "/api/v1/staff/payroll/doctor-commission/payments/"),
    ("POST", "/api/v1/staff/payroll/doctor-commission/payments/"),
    ("POST", "/api/v1/inventory/treatment-consumptions/"),
    ("GET", "/api/v1/admin/identity/users/"),
    ("POST", "/api/v1/admin/identity/users/"),
    ("GET", "/api/v1/admin/identity/users/999999/"),
    ("PATCH", "/api/v1/admin/identity/users/999999/"),
    ("PUT", "/api/v1/admin/identity/users/999999/roles/"),
    ("POST", "/api/v1/admin/identity/users/999999/password/"),
    ("POST", "/api/v1/admin/identity/users/999999/lock/"),
    ("GET", "/api/v1/admin/identity/roles/"),
    ("POST", "/api/v1/admin/identity/roles/"),
    ("GET", "/api/v1/admin/identity/roles/999999/"),
    ("PATCH", "/api/v1/admin/identity/roles/999999/"),
    ("GET", "/api/v1/admin/identity/permissions/"),
    ("GET", "/api/v1/admin/audit/events/"),
    ("GET", "/api/v1/patients/"),
    ("POST", "/api/v1/patients/"),
    ("GET", "/api/v1/patients/00000000-0000-4000-8000-000000000001/"),
    ("PATCH", "/api/v1/patients/00000000-0000-4000-8000-000000000001/"),
    ("GET", "/api/v1/patients/00000000-0000-4000-8000-000000000001/documents/"),
    ("POST", "/api/v1/patients/00000000-0000-4000-8000-000000000001/documents/"),
    (
        "GET",
        "/api/v1/patients/00000000-0000-4000-8000-000000000001/documents/"
        "00000000-0000-4000-8000-000000000002/download/",
    ),
    ("GET", "/api/v1/patients/00000000-0000-4000-8000-000000000001/medical/"),
    ("PUT", "/api/v1/patients/00000000-0000-4000-8000-000000000001/medical/"),
    ("GET", "/api/v1/patients/00000000-0000-4000-8000-000000000001/installments/"),
    (
        "GET",
        "/api/v1/patients/00000000-0000-4000-8000-000000000001/installments/eligible-obligations/",
    ),
    ("POST", "/api/v1/patients/00000000-0000-4000-8000-000000000001/installments/create/"),
    (
        "POST",
        "/api/v1/patients/00000000-0000-4000-8000-000000000001/installments/00000000-0000-4000-8000-000000000002/pay/",
    ),
    ("GET", "/api/v1/patients/00000000-0000-4000-8000-000000000001/zero-receipts/"),
    ("POST", "/api/v1/patients/00000000-0000-4000-8000-000000000001/zero-receipts/"),
    ("POST", "/api/v1/patients/00000000-0000-4000-8000-000000000001/discounts/"),
    ("GET", "/api/v1/treatments/laboratory-orders/"),
    ("POST", "/api/v1/treatments/laboratory-orders/"),
    ("GET", "/api/v1/treatments/laboratory-orders/00000000-0000-4000-8000-000000000001/"),
    ("PATCH", "/api/v1/treatments/laboratory-orders/00000000-0000-4000-8000-000000000001/"),
    ("GET", "/api/v1/patients/options/"),
    ("POST", "/api/v1/patients/options/"),
    ("PATCH", "/api/v1/patients/options/999999/"),
    ("GET", "/api/v1/patients/00000000-0000-4000-8000-000000000001/organization-history/"),
    ("GET", "/api/v1/patients/00000000-0000-4000-8000-000000000001/primary-doctor-history/"),
    ("GET", "/api/v1/organizations/"),
    ("POST", "/api/v1/organizations/"),
    ("GET", "/api/v1/organizations/999999/"),
    ("PATCH", "/api/v1/organizations/999999/"),
    ("GET", "/api/v1/doctors/"),
    ("POST", "/api/v1/doctors/"),
    ("GET", "/api/v1/doctors/00000000-0000-4000-8000-000000000001/"),
    ("PATCH", "/api/v1/doctors/00000000-0000-4000-8000-000000000001/"),
    # Appointment objects: every read/write action has its own permission boundary.
    ("GET", "/api/v1/appointments/"),
    ("POST", "/api/v1/appointments/"),
    ("GET", "/api/v1/appointments/00000000-0000-4000-8000-000000000001/"),
    ("PATCH", "/api/v1/appointments/00000000-0000-4000-8000-000000000001/"),
    ("POST", "/api/v1/appointments/00000000-0000-4000-8000-000000000001/cancel/"),
    ("GET", "/api/v1/appointments/00000000-0000-4000-8000-000000000001/history/"),
    ("POST", "/api/v1/appointments/00000000-0000-4000-8000-000000000001/reschedule/"),
    ("POST", "/api/v1/appointments/00000000-0000-4000-8000-000000000001/link-patient/"),
    ("GET", "/api/v1/appointments/patients/00000000-0000-4000-8000-000000000001/upcoming/"),
    # Financial records and cashbox objects must not be discoverable without finance grants.
    ("GET", "/api/v1/finance/payment-channels/"),
    ("POST", "/api/v1/finance/payment-channels/"),
    ("POST", "/api/v1/finance/payment-channels/00000000-0000-4000-8000-000000000001/deactivate/"),
    ("GET", "/api/v1/finance/patient-payments/"),
    ("POST", "/api/v1/finance/patient-payments/"),
    ("GET", "/api/v1/finance/cashbox/"),
    ("GET", "/api/v1/finance/cashbox/movements/"),
    ("POST", "/api/v1/finance/cashbox/adjustments/"),
    ("GET", "/api/v1/finance/expenses/"),
    ("POST", "/api/v1/finance/expenses/"),
    ("POST", "/api/v1/finance/expenses/00000000-0000-4000-8000-000000000001/reversals/"),
    ("GET", "/api/v1/finance/reports/payment-breakdown/"),
]


@pytest.mark.django_db
@pytest.mark.parametrize(("method", "path"), PROTECTED_OPERATIONS)
def test_protected_operation_rejects_authenticated_user_without_permissions(
    method: str, path: str
) -> None:
    user = User.objects.create_user(
        username=f"permission-denied-{method.lower()}-{abs(hash(path))}",
        password="Strong-test-password-123",
    )
    IdentityProfile.objects.create(user=user)
    client = APIClient()
    client.force_authenticate(user=user)

    if method == "GET":
        response = client.get(path)
    else:
        response = getattr(client, method.lower())(path, {}, format="json")

    assert response.status_code == 403, f"{method} {path} returned {response.status_code}"


@pytest.mark.django_db
def test_patient_archive_route_is_not_registered_even_for_administrators() -> None:
    admin = User.objects.create_superuser(
        username="no-patient-archive-admin",
        password="Strong-test-password-123",
    )
    client = APIClient()
    client.force_authenticate(user=admin)

    response = client.post("/api/v1/patients/00000000-0000-4000-8000-000000000001/archive/")

    assert response.status_code == 404


@pytest.mark.django_db
@pytest.mark.parametrize("role_code", ["receptionist", "reception", "secretary"])
def test_reception_aliases_cannot_inherit_financial_administration(role_code: str) -> None:
    user = User.objects.create_user(username="reception-boundary-" + role_code)
    profile = IdentityProfile.objects.create(user=user)
    reception, _ = Role.objects.get_or_create(code=role_code, defaults={"name": role_code})
    additional = Role.objects.create(code="additional_finance", name="Additional finance")
    codes = (
        "finance.cashbox.view",
        "finance.cashbox.adjust",
        "finance.expense.view",
        "finance.expense.create",
        "finance.expense.reverse",
        "finance.payment_channel.manage",
        "finance.apply_patient_discount",
        "audit.read",
        "finance.patient_payment.view",
        "patients.read",
    )
    for code in codes:
        permission, _ = PermissionCode.objects.update_or_create(
            code=code,
            defaults={"description": code, "is_active": True},
        )
        additional.permissions.add(permission)
    profile.roles.add(reception, additional)
    client = APIClient()
    client.force_authenticate(user=user)
    for method, path in (
        ("GET", "/api/v1/finance/cashbox/"),
        ("GET", "/api/v1/finance/cashbox/movements/"),
        ("POST", "/api/v1/finance/cashbox/adjustments/"),
        ("GET", "/api/v1/finance/expenses/"),
        ("POST", "/api/v1/finance/expenses/"),
        ("GET", "/api/v1/admin/audit/events/"),
        ("POST", "/api/v1/patients/00000000-0000-4000-8000-000000000001/discounts/"),
    ):
        response = client.get(path) if method == "GET" else client.post(path, {}, format="json")
        assert response.status_code == 403, (method, path, response.data)
    assert client.get("/api/v1/finance/patient-payments/").status_code == 200
    assert client.get("/api/v1/patients/").status_code == 200


@pytest.mark.django_db
def test_retired_doctor_schedules_route_is_not_registered() -> None:
    admin = User.objects.create_superuser(
        username="no-doctor-schedule-admin",
        password="Strong-test-password-123",
    )
    client = APIClient()
    client.force_authenticate(user=admin)
    path = "/api/v1/appointments/schedules/00000000-0000-4000-8000-000000000001/"
    assert client.get(path).status_code == 404
    assert client.put(path, {}, format="json").status_code == 404
