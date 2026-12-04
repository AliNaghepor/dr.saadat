"""End-to-end tests for the identity HTTP API."""

from django.contrib.auth import get_user_model
import pytest
from rest_framework.test import APIClient

from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role

User = get_user_model()


def _csrf_token(client: APIClient) -> str:
    response = client.get("/api/v1/auth/csrf/")
    assert response.status_code == 200
    return response.data["csrf_token"]


@pytest.mark.django_db
def test_login_rotates_session_and_returns_effective_identity() -> None:
    user = User.objects.create_user(username="doctor", password="Strong-test-password-123")
    profile = IdentityProfile.objects.create(user=user)
    permission = PermissionCode.objects.get(code="patients.read")
    role = Role.objects.create(code="doctor", name="Doctor")
    role.permissions.add(permission)
    profile.roles.add(role)

    client = APIClient(enforce_csrf_checks=True)
    client.get("/api/v1/auth/csrf/")
    session = client.session
    session["pre_login_marker"] = "preserved"
    session.save()
    old_session_key = session.session_key
    token = _csrf_token(client)

    response = client.post(
        "/api/v1/auth/login/",
        {"username": "doctor", "password": "Strong-test-password-123"},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )

    assert response.status_code == 200
    assert response.data["user"]["username"] == "doctor"
    assert response.data["user"]["account_status"] == "active"
    assert response.data["user"]["must_change_password"] is False
    assert response.data["user"]["roles"] == ["doctor"]
    assert response.data["user"]["permissions"] == ["patients.read"]
    assert response.data["csrf_token"]
    assert client.session.session_key != old_session_key
    assert client.session["pre_login_marker"] == "preserved"


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("username", "password"),
    [
        ("missing-user", "Wrong-password-123"),
        ("existing-user", "Wrong-password-123"),
    ],
)
def test_login_uses_same_error_for_unknown_user_and_wrong_password(
    username: str,
    password: str,
) -> None:
    User.objects.create_user(username="existing-user", password="Strong-test-password-123")
    client = APIClient(enforce_csrf_checks=True)
    token = _csrf_token(client)

    response = client.post(
        "/api/v1/auth/login/",
        {"username": username, "password": password},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )

    assert response.status_code == 401
    assert response.data["error"]["code"] == "AUTHENTICATION_FAILED"


@pytest.mark.django_db
def test_login_rejects_missing_csrf_token() -> None:
    User.objects.create_user(username="doctor", password="Strong-test-password-123")
    client = APIClient(enforce_csrf_checks=True)

    response = client.post(
        "/api/v1/auth/login/",
        {"username": "doctor", "password": "Strong-test-password-123"},
        format="json",
    )

    assert response.status_code == 403


@pytest.mark.django_db
def test_login_rejects_unknown_request_fields() -> None:
    User.objects.create_user(username="doctor", password="Strong-test-password-123")
    client = APIClient(enforce_csrf_checks=True)
    token = _csrf_token(client)

    response = client.post(
        "/api/v1/auth/login/",
        {
            "username": "doctor",
            "password": "Strong-test-password-123",
            "is_superuser": True,
        },
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )

    assert response.status_code == 400


@pytest.mark.django_db
@pytest.mark.parametrize("account_state", ["locked", "inactive", "missing_profile"])
def test_login_rejects_accounts_without_clinic_access(account_state: str) -> None:
    user = User.objects.create_user(username="staff", password="Strong-test-password-123")
    if account_state == "locked":
        IdentityProfile.objects.create(user=user, is_locked=True)
    elif account_state == "inactive":
        user.is_active = False
        user.save(update_fields=["is_active"])
        IdentityProfile.objects.create(user=user)

    client = APIClient(enforce_csrf_checks=True)
    token = _csrf_token(client)
    response = client.post(
        "/api/v1/auth/login/",
        {"username": "staff", "password": "Strong-test-password-123"},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )

    assert response.status_code == 401


@pytest.mark.django_db
def test_authenticated_user_can_read_identity_and_permissions() -> None:
    user = User.objects.create_user(username="doctor", password="Strong-test-password-123")
    profile = IdentityProfile.objects.create(user=user)
    permission = PermissionCode.objects.get(code="patients.read")
    role = Role.objects.create(code="doctor", name="Doctor")
    role.permissions.add(permission)
    profile.roles.add(role)

    client = APIClient()
    client.force_authenticate(user=user)

    identity_response = client.get("/api/v1/auth/me/")
    permissions_response = client.get("/api/v1/auth/permissions/")

    assert identity_response.status_code == 200
    assert identity_response.data["username"] == "doctor"
    assert identity_response.data["must_change_password"] is False
    assert identity_response.data["permissions"] == ["patients.read"]
    assert permissions_response.data == {"permissions": ["patients.read"]}


@pytest.mark.django_db
def test_logout_invalidates_session_and_protected_endpoint_requires_login() -> None:
    user = User.objects.create_user(username="doctor", password="Strong-test-password-123")
    IdentityProfile.objects.create(user=user)
    client = APIClient(enforce_csrf_checks=True)
    token = _csrf_token(client)
    login_response = client.post(
        "/api/v1/auth/login/",
        {"username": "doctor", "password": "Strong-test-password-123"},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert login_response.status_code == 200

    token = _csrf_token(client)
    logout_response = client.post(
        "/api/v1/auth/logout/",
        {},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )

    assert logout_response.status_code == 204
    assert client.get("/api/v1/auth/me/").status_code == 401


@pytest.mark.django_db
def test_logout_requires_csrf_protection() -> None:
    user = User.objects.create_user(username="doctor", password="Strong-test-password-123")
    IdentityProfile.objects.create(user=user)
    client = APIClient(enforce_csrf_checks=True)
    token = _csrf_token(client)
    login_response = client.post(
        "/api/v1/auth/login/",
        {"username": "doctor", "password": "Strong-test-password-123"},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert login_response.status_code == 200

    response = client.post("/api/v1/auth/logout/", {}, format="json")

    assert response.status_code == 403


@pytest.mark.django_db
def test_superuser_without_profile_receives_active_permission_catalog() -> None:
    user = User.objects.create_superuser(
        username="admin",
        password="Strong-test-password-123",
        email="admin@example.test",
    )
    client = APIClient()
    client.force_authenticate(user=user)

    response = client.get("/api/v1/auth/me/")

    assert response.status_code == 200
    assert response.data["account_status"] == "active"
    assert "patients.read" in response.data["permissions"]


@pytest.mark.django_db
def test_first_login_requires_password_change_before_clinic_api_access() -> None:
    user = User.objects.create_user(username="first-login", password="Temporary-Strong-123")
    profile = IdentityProfile.objects.create(user=user, must_change_password=True)
    client = APIClient(enforce_csrf_checks=True)
    token = _csrf_token(client)

    login_response = client.post(
        "/api/v1/auth/login/",
        {"username": "first-login", "password": "Temporary-Strong-123"},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )

    assert login_response.status_code == 200
    assert login_response.data["user"]["must_change_password"] is True
    old_session_key = client.session.session_key
    identity_response = client.get("/api/v1/auth/me/")
    assert identity_response.status_code == 200
    assert identity_response.data["must_change_password"] is True
    assert client.get("/api/v1/auth/permissions/").status_code == 403
    assert client.get("/api/v1/patients/").status_code == 403

    change_response = client.post(
        "/api/v1/auth/password/change/",
        {
            "current_password": "Temporary-Strong-123",
            "new_password": "Permanent-Strong-456",
        },
        format="json",
        HTTP_X_CSRFTOKEN=login_response.data["csrf_token"],
    )

    assert change_response.status_code == 204
    assert client.session.session_key != old_session_key
    profile.refresh_from_db()
    user.refresh_from_db()
    assert profile.must_change_password is False
    assert user.check_password("Permanent-Strong-456")
    assert client.get("/api/v1/auth/permissions/").status_code == 200


@pytest.mark.django_db
def test_password_change_rejects_wrong_current_password() -> None:
    user = User.objects.create_user(username="password-owner", password="Temporary-Strong-123")
    IdentityProfile.objects.create(user=user, must_change_password=True)
    client = APIClient(enforce_csrf_checks=True)
    token = _csrf_token(client)
    login_response = client.post(
        "/api/v1/auth/login/",
        {"username": "password-owner", "password": "Temporary-Strong-123"},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert login_response.status_code == 200

    response = client.post(
        "/api/v1/auth/password/change/",
        {"current_password": "wrong-password", "new_password": "Permanent-Strong-456"},
        format="json",
        HTTP_X_CSRFTOKEN=login_response.data["csrf_token"],
    )

    assert response.status_code == 400
    user.refresh_from_db()
    assert user.check_password("Temporary-Strong-123")
    assert user.identity_profile.must_change_password is True


@pytest.mark.django_db
def test_locking_account_revokes_access_for_existing_session() -> None:
    user = User.objects.create_user(username="doctor", password="Strong-test-password-123")
    profile = IdentityProfile.objects.create(user=user)
    client = APIClient(enforce_csrf_checks=True)
    token = _csrf_token(client)
    login_response = client.post(
        "/api/v1/auth/login/",
        {"username": "doctor", "password": "Strong-test-password-123"},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert login_response.status_code == 200

    profile.lock_account()

    response = client.get("/api/v1/auth/me/")

    assert response.status_code == 401
