"""Cross-module deny-by-default permission matrix regression tests."""

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from dr_saadat.apps.identity.models import IdentityProfile

User = get_user_model()

# Exercise every currently implemented protected route with a valid HTTP method.
# The referenced objects deliberately do not need to exist: permission checks
# must reject the request before any object lookup or mutation is attempted.
PROTECTED_OPERATIONS = [
    ("POST", "/api/v1/auth/logout/"),
    ("GET", "/api/v1/auth/me/"),
    ("GET", "/api/v1/auth/permissions/"),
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
    ("POST", "/api/v1/patients/00000000-0000-4000-8000-000000000001/archive/"),
    ("GET", "/api/v1/patients/00000000-0000-4000-8000-000000000001/medical/"),
    ("PUT", "/api/v1/patients/00000000-0000-4000-8000-000000000001/medical/"),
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
