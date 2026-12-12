"""Staff directory profile and permission contract tests."""

from datetime import date

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.workforce.models import StaffMember

User = get_user_model()


def _client_with_permissions(*codes: str) -> APIClient:
    user = User.objects.create_user(
        username=f"staff-user-{User.objects.count()}",
        password="Strong-test-password-123",
    )
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(code=f"staff_test_{User.objects.count()}", name="Staff test")
    role.permissions.set(PermissionCode.objects.filter(code__in=codes))
    profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.mark.django_db
def test_staff_profile_create_search_and_update() -> None:
    manager = User.objects.create_superuser(
        username="staff-manager", password="Strong-test-password-123"
    )
    client = APIClient()
    client.force_authenticate(user=manager)

    created = client.post(
        "/api/v1/staff/",
        {
            "full_name": "مریم احمدی",
            "phone": "02112345678",
            "mobile": "09120000000",
            "position_code": "receptionist",
            "start_date": "2026-01-01",
        },
        format="json",
    )
    assert created.status_code == 201
    staff_id = created.data["id"]
    assert StaffMember.objects.filter(pk=staff_id, created_by=manager).exists()

    search = client.get("/api/v1/staff/", {"q": "مریم"})
    assert search.status_code == 200
    assert [item["id"] for item in search.data["results"]] == [staff_id]

    updated = client.patch(
        f"/api/v1/staff/{staff_id}/",
        {"status": StaffMember.Status.ON_LEAVE, "end_date": "2026-12-31"},
        format="json",
    )
    assert updated.status_code == 200
    assert updated.data["status"] == StaffMember.Status.ON_LEAVE


@pytest.mark.django_db
def test_staff_profile_links_optional_user_without_exposing_credentials() -> None:
    manager = User.objects.create_superuser(
        username="staff-link-manager", password="Strong-test-password-123"
    )
    linked_user = User.objects.create_user(
        username="staff-linked-user", password="Strong-test-password-123"
    )
    client = APIClient()
    client.force_authenticate(user=manager)

    response = client.post(
        "/api/v1/staff/",
        {
            "full_name": "Linked Staff",
            "position_code": "assistant",
            "linked_user": str(linked_user.pk),
        },
        format="json",
    )
    assert response.status_code == 201
    assert StaffMember.objects.get(pk=response.data["id"]).linked_user == linked_user
    assert "password" not in response.data
    assert "password_hash" not in response.data


@pytest.mark.django_db
def test_staff_profile_rejects_duplicate_linked_user() -> None:
    manager = User.objects.create_superuser(
        username="staff-duplicate-manager", password="Strong-test-password-123"
    )
    linked_user = User.objects.create_user(
        username="staff-duplicate-user", password="Strong-test-password-123"
    )
    client = APIClient()
    client.force_authenticate(user=manager)
    payload = {
        "full_name": "First Staff",
        "position_code": "assistant",
        "linked_user": str(linked_user.pk),
    }
    assert client.post("/api/v1/staff/", payload, format="json").status_code == 201
    duplicate = client.post(
        "/api/v1/staff/", {**payload, "full_name": "Second Staff"}, format="json"
    )
    assert duplicate.status_code == 409
    assert StaffMember.objects.filter(linked_user=linked_user).count() == 1


@pytest.mark.django_db
def test_staff_profile_rejects_invalid_employment_date_range() -> None:
    manager = User.objects.create_superuser(
        username="staff-date-manager", password="Strong-test-password-123"
    )
    client = APIClient()
    client.force_authenticate(user=manager)
    response = client.post(
        "/api/v1/staff/",
        {
            "full_name": "Date Invalid",
            "position_code": "assistant",
            "start_date": date(2026, 12, 31).isoformat(),
            "end_date": date(2026, 1, 1).isoformat(),
        },
        format="json",
    )
    assert response.status_code == 400
    assert StaffMember.objects.count() == 0


@pytest.mark.django_db
def test_staff_directory_read_and_manage_permissions_are_separate() -> None:
    reader = _client_with_permissions("staff.directory.view")
    assert reader.get("/api/v1/staff/").status_code == 200
    assert (
        reader.post(
            "/api/v1/staff/",
            {"full_name": "Forbidden", "position_code": "assistant"},
            format="json",
        ).status_code
        == 403
    )

    manager = _client_with_permissions("staff.directory.manage")
    assert (
        manager.post(
            "/api/v1/staff/",
            {"full_name": "Allowed", "position_code": "assistant"},
            format="json",
        ).status_code
        == 201
    )


@pytest.mark.django_db
def test_staff_directory_rejects_unknown_query_and_overposted_fields() -> None:
    manager = User.objects.create_superuser(
        username="staff-strict-manager", password="Strong-test-password-123"
    )
    client = APIClient()
    client.force_authenticate(user=manager)
    assert client.get("/api/v1/staff/", {"unexpected": "value"}).status_code == 400
    response = client.post(
        "/api/v1/staff/",
        {
            "full_name": "Overposted",
            "position_code": "assistant",
            "created_by": manager.pk,
            "updated_by": manager.pk,
        },
        format="json",
    )
    assert response.status_code == 400
    assert not StaffMember.objects.filter(full_name="Overposted").exists()


@pytest.mark.django_db
def test_staff_directory_manager_cannot_change_payroll_identity_scope() -> None:
    owner = User.objects.create_superuser(username="staff-link-owner")
    original_user = User.objects.create_user(username="original-payroll-user")
    staff = StaffMember.objects.create(
        full_name="Protected payroll",
        position_code="assistant",
        linked_user=original_user,
        created_by=owner,
        updated_by=owner,
    )
    client = _client_with_permissions("staff.directory.manage", "payroll.statement.view")
    actor = User.objects.order_by("-pk").first()
    url = f"/api/v1/staff/{staff.pk}/"
    assert actor is not None
    assert client.patch(url, {"linked_user": actor.pk}, format="json").status_code == 403
    assert client.patch(url, {"linked_user": None}, format="json").status_code == 403
    assert actor is not None
    assert (
        client.post(
            "/api/v1/staff/",
            {
                "full_name": "Unauthorized link",
                "position_code": "assistant",
                "linked_user": actor.pk,
            },
            format="json",
        ).status_code
        == 403
    )
    assert client.patch(url, {"full_name": "Updated payroll"}, format="json").status_code == 200
    staff.refresh_from_db()
    assert staff.linked_user_id == original_user.pk
