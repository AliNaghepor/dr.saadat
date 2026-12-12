import base64

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, override_settings

from dr_saadat.apps.clinic.license_artifact import LicenseArtifactError
from dr_saadat.apps.clinic.models import ClinicProfile, Installation
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.config.settings import MIDDLEWARE

User = get_user_model()
pytestmark = pytest.mark.django_db

STATUS = "/api/v1/setup/status/"
INITIALIZE = "/api/v1/setup/initialize/"
TOKEN = base64.b64encode(b"b" * 32).decode()


def payload() -> dict[str, str]:
    return {
        "clinic_name": "Test Clinic",
        "responsible_doctor_name": "Test Doctor",
        "first_name": "Clinic",
        "last_name": "Manager",
        "username": "clinic_manager",
        "password": "Strong-unique-Setup-Passphrase-742!",
    }


@pytest.fixture
def pending_installation() -> Installation:
    call_command("provision_installation", name="New clinic", enable_initial_setup=True)
    return Installation.objects.get()


@pytest.fixture
def authorized_client(monkeypatch: pytest.MonkeyPatch) -> Client:
    monkeypatch.setenv("DR_INITIAL_SETUP_TOKEN", TOKEN)
    client = Client(enforce_csrf_checks=True)
    csrf = client.get("/api/v1/auth/csrf/").json()["csrf_token"]
    client.defaults["HTTP_X_CSRFTOKEN"] = csrf
    client.defaults["HTTP_X_DR_SETUP_TOKEN"] = TOKEN
    return client


def test_setup_requires_license_in_production(
    monkeypatch: pytest.MonkeyPatch, pending_installation: Installation
) -> None:
    def unlicensed(*, allow_expired_for_read_only: bool = False) -> None:
        raise LicenseArtifactError("activation_required")

    monkeypatch.setattr("dr_saadat.apps.clinic.license_middleware.check_host_license", unlicensed)
    with override_settings(MIDDLEWARE=MIDDLEWARE):
        client = Client()
        assert client.get(STATUS).status_code == 403
        assert (
            client.post(INITIALIZE, payload(), content_type="application/json").status_code == 403
        )
    assert not User.objects.exists()


def test_setup_creates_non_superuser_manager_once(
    pending_installation: Installation, authorized_client: Client
) -> None:
    seeded_role = Role.objects.get(code="manager")
    assert authorized_client.get(STATUS).json() == {"state": "pending"}
    response = authorized_client.post(INITIALIZE, payload(), content_type="application/json")
    assert response.status_code == 201
    pending_installation.refresh_from_db()
    assert pending_installation.setup_state == "complete"
    user = User.objects.get(username="clinic_manager")
    assert user.check_password(payload()["password"])
    assert not user.is_superuser
    assert not user.is_staff
    assert user.has_perm("users.manage")
    assert IdentityProfile.objects.get(user=user).roles.get() == seeded_role
    assert seeded_role.permissions.count() == (
        PermissionCode.objects.filter(is_active=True).count()
    )
    assert ClinicProfile.objects.get(installation=pending_installation).name == "Test Clinic"
    assert authorized_client.get(STATUS).json() == {"state": "login"}
    assert (
        authorized_client.post(
            INITIALIZE, {**payload(), "username": "second_manager"}, content_type="application/json"
        ).status_code
        == 409
    )
    assert User.objects.count() == 1
    assert (
        authorized_client.post(
            "/api/v1/auth/login/",
            {"username": "clinic_manager", "password": payload()["password"]},
            content_type="application/json",
        ).status_code
        == 200
    )


def test_setup_requires_csrf_and_host_authorization(
    pending_installation: Installation, authorized_client: Client
) -> None:
    assert (
        authorized_client.post(
            INITIALIZE, payload(), content_type="application/json", HTTP_X_CSRFTOKEN=""
        ).status_code
        == 403
    )
    assert (
        authorized_client.post(
            INITIALIZE, payload(), content_type="application/json", HTTP_X_DR_SETUP_TOKEN=""
        ).status_code
        == 403
    )
    assert not User.objects.exists()


def test_setup_rejects_privilege_injection_and_weak_password(
    pending_installation: Installation, authorized_client: Client
) -> None:
    assert (
        authorized_client.post(
            INITIALIZE, {**payload(), "is_superuser": True}, content_type="application/json"
        ).status_code
        == 400
    )
    assert (
        authorized_client.post(
            INITIALIZE, {**payload(), "password": "12345678"}, content_type="application/json"
        ).status_code
        == 400
    )
    assert not User.objects.exists()
    pending_installation.refresh_from_db()
    assert pending_installation.setup_state == "pending"


@pytest.mark.parametrize("state", ["disabled", "complete"])
def test_existing_installation_without_users_requires_recovery(
    state: str, authorized_client: Client
) -> None:
    installation = Installation.objects.create(setup_state=state)
    ClinicProfile.objects.create(installation=installation, name="Existing")
    assert authorized_client.get(STATUS).json() == {"state": "recovery_required"}
    assert (
        authorized_client.post(INITIALIZE, payload(), content_type="application/json").status_code
        == 409
    )
    with pytest.raises(CommandError, match="fresh installation"):
        call_command("provision_installation", name="Replacement", enable_initial_setup=True)
    assert not User.objects.exists()
