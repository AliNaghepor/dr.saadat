"""HTTP security, privacy logging, and direct API authorization regression tests."""

import json
import logging

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, override_settings
from rest_framework.test import APIClient

from dr_saadat.apps.core.api.logging import SafeJSONFormatter
from dr_saadat.apps.identity.models import IdentityProfile
from dr_saadat.config.settings import _allow_insecure_loopback_cookies, _boolean

User = get_user_model()


def test_session_and_csrf_cookie_policy_is_secure_and_http_only() -> None:
    expected_secure = (
        not _boolean("DJANGO_DEBUG", False) and not settings.ALLOW_INSECURE_LOOPBACK_COOKIES
    )

    assert settings.SESSION_COOKIE_HTTPONLY is True
    assert settings.SESSION_COOKIE_SECURE is expected_secure
    assert settings.SESSION_COOKIE_SAMESITE == "Lax"
    assert settings.CSRF_COOKIE_HTTPONLY is True
    assert settings.CSRF_COOKIE_SECURE is expected_secure
    assert settings.CSRF_COOKIE_SAMESITE == "Lax"


@pytest.mark.django_db
def test_csrf_endpoint_sets_protected_cookie_and_returns_masked_token() -> None:
    client = APIClient(enforce_csrf_checks=True)

    response = client.get("/api/v1/auth/csrf/")

    assert response.status_code == 200
    assert response.data["csrf_token"]
    cookie = response.cookies["csrftoken"]
    assert cookie["httponly"] is True
    assert bool(cookie["secure"]) is (
        not _boolean("DJANGO_DEBUG", False) and not settings.ALLOW_INSECURE_LOOPBACK_COOKIES
    )
    assert cookie["samesite"] == "Lax"


@pytest.mark.django_db
def test_login_rejects_missing_csrf_token() -> None:
    User.objects.create_user(username="csrf-user", password="Strong-test-password-123")
    client = APIClient(enforce_csrf_checks=True)

    response = client.post(
        "/api/v1/auth/login/",
        {"username": "csrf-user", "password": "Strong-test-password-123"},
        format="json",
    )

    assert response.status_code == 403


def test_insecure_cookie_exception_is_allowed_for_explicit_loopback_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DJANGO_ALLOW_INSECURE_LOOPBACK_COOKIES", "true")
    monkeypatch.setenv("DJANGO_SECURE_SSL_REDIRECT", "false")
    monkeypatch.setenv("DJANGO_SECURE_HSTS_SECONDS", "0")

    assert (
        _allow_insecure_loopback_cookies(
            debug=False,
            allowed_hosts=["127.0.0.1", "localhost"],
            database_host="127.0.0.1",
        )
        is True
    )


@pytest.mark.parametrize(
    ("debug", "allowed_hosts", "database_host", "redirect", "hsts"),
    [
        (True, ["127.0.0.1"], "127.0.0.1", "false", "0"),
        (False, ["clinic.example"], "127.0.0.1", "false", "0"),
        (False, ["127.0.0.1"], "db.example", "false", "0"),
        (False, ["127.0.0.1"], "127.0.0.1", "true", "0"),
        (False, ["127.0.0.1"], "127.0.0.1", "false", "3600"),
    ],
)
def test_insecure_cookie_exception_fails_closed_outside_loopback_contract(
    monkeypatch: pytest.MonkeyPatch,
    debug: bool,
    allowed_hosts: list[str],
    database_host: str,
    redirect: str,
    hsts: str,
) -> None:
    from django.core.exceptions import ImproperlyConfigured

    monkeypatch.setenv("DJANGO_ALLOW_INSECURE_LOOPBACK_COOKIES", "true")
    monkeypatch.setenv("DJANGO_SECURE_SSL_REDIRECT", redirect)
    monkeypatch.setenv("DJANGO_SECURE_HSTS_SECONDS", hsts)

    with pytest.raises(ImproperlyConfigured):
        _allow_insecure_loopback_cookies(
            debug=debug,
            allowed_hosts=allowed_hosts,
            database_host=database_host,
        )


def test_insecure_cookie_exception_is_disabled_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DJANGO_ALLOW_INSECURE_LOOPBACK_COOKIES", raising=False)

    assert (
        _allow_insecure_loopback_cookies(
            debug=False,
            allowed_hosts=["127.0.0.1"],
            database_host="127.0.0.1",
        )
        is False
    )


def test_security_middleware_redirects_http_and_sets_hsts_on_https() -> None:
    with override_settings(SECURE_SSL_REDIRECT=True, SECURE_HSTS_SECONDS=3600):
        client = Client()
        redirect = client.get("/api/v1/health/live/")
        secure_response = client.get("/api/v1/health/live/", secure=True)

    assert redirect.status_code == 301
    assert redirect["Location"].startswith("https://")
    assert secure_response.status_code == 200
    assert secure_response["Strict-Transport-Security"] == "max-age=3600"


def test_api_does_not_enable_wildcard_or_implicit_cors() -> None:
    response = Client().get(
        "/api/v1/health/live/",
        HTTP_ORIGIN="https://untrusted.example",
    )

    assert "Access-Control-Allow-Origin" not in response
    assert "Access-Control-Allow-Credentials" not in response


@pytest.mark.parametrize(
    "origin",
    [
        "https://clinic.example/path",
        "https://clinic.example/",
        "https://clinic.example?",
        "https://clinic.example#",
        "https://user:password@clinic.example",
        "ftp://clinic.example",
        "https://clinic.example?query=1",
        "https://clinic.example#fragment",
        "https://clinic.example:99999",
        "https://*.example.com",
        "https://*",
        "http://insecure.example",
    ],
)
def test_csrf_trusted_origin_parser_rejects_non_origin_values(
    monkeypatch: pytest.MonkeyPatch,
    origin: str,
) -> None:
    from django.core.exceptions import ImproperlyConfigured

    from dr_saadat.config.settings import _trusted_origins

    monkeypatch.setattr("dr_saadat.config.settings.DEBUG", False)
    monkeypatch.setenv("DJANGO_CSRF_TRUSTED_ORIGINS", origin)
    with pytest.raises(ImproperlyConfigured):
        _trusted_origins()


def test_csrf_trusted_origin_parser_deduplicates_valid_origins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dr_saadat.config.settings import _trusted_origins

    monkeypatch.setattr("dr_saadat.config.settings.DEBUG", True)
    monkeypatch.setenv(
        "DJANGO_CSRF_TRUSTED_ORIGINS",
        "https://clinic.example, https://clinic.example, http://localhost:3000",
    )

    assert _trusted_origins() == [
        "https://clinic.example",
        "http://localhost:3000",
    ]


def test_log_formatter_redacts_patient_and_clinical_values() -> None:
    record = logging.LogRecord(
        "dr_saadat",
        logging.ERROR,
        __file__,
        20,
        (
            'patient_name="Test Patient" national_code=0012345678 '
            "phone_number=09120000000 diagnosis=Sensitive diagnosis "
            "clinical_note=Private note medication=Sensitive medicine "
            "password=plain-secret token=access-token"
        ),
        (),
        None,
    )

    payload = json.loads(SafeJSONFormatter().format(record))
    serialized = json.dumps(payload)

    for value in (
        "Test Patient",
        "0012345678",
        "09120000000",
        "Sensitive diagnosis",
        "Private note",
        "Sensitive medicine",
        "plain-secret",
        "access-token",
    ):
        assert value not in serialized

    assert serialized.count("[REDACTED]") >= 8


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/admin/identity/users/",
        "/api/v1/admin/identity/roles/",
        "/api/v1/admin/audit/events/",
    ],
)
@pytest.mark.django_db
def test_sensitive_api_routes_reject_anonymous_direct_requests(path: str) -> None:
    response = APIClient().get(path)

    assert response.status_code == 401


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("path", "permission_code"),
    [
        ("/api/v1/admin/identity/users/", "users.manage"),
        ("/api/v1/admin/identity/roles/", "roles.manage"),
        ("/api/v1/admin/audit/events/", "audit.read"),
    ],
)
def test_sensitive_api_routes_enforce_server_side_permissions(
    path: str,
    permission_code: str,
) -> None:
    user = User.objects.create_user(
        username=f"no-{permission_code.replace('.', '-')}",
        password="Strong-test-password-123",
    )
    IdentityProfile.objects.create(user=user)
    client = APIClient()
    client.force_authenticate(user=user)

    response = client.get(path)

    assert response.status_code == 403


def test_structured_logging_redacts_database_urls_and_bearer_tokens() -> None:
    secret_url = "postgresql://private-user:private-password@db.internal/clinic"
    secret_token = "Bearer eyJhbGciOiJIUzI1NiJ9.private.payload"
    record = logging.LogRecord(
        "dr_saadat",
        logging.ERROR,
        __file__,
        20,
        "database_url=%s authorization=%s",
        (secret_url, secret_token),
        None,
    )
    record.exc_info = (RuntimeError, RuntimeError(secret_url), None)

    serialized = SafeJSONFormatter().format(record)

    assert secret_url not in serialized
    assert "private-password" not in serialized
    assert secret_token.removeprefix("Bearer ") not in serialized
    assert "authorization=[REDACTED]" in serialized

    record.msg = "Upstream rejected %s"
    record.args = (secret_token,)
    standalone = SafeJSONFormatter().format(record)
    assert secret_token.removeprefix("Bearer ") not in standalone
    assert "Bearer [REDACTED]" in standalone
