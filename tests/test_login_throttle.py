import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APIClient

from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.identity.models import IdentityProfile, LoginThrottle

User = get_user_model()


@pytest.mark.django_db
def test_login_is_throttled_after_configured_account_ip_limit() -> None:
    user = User.objects.create_user(username="doctor", password="Strong-test-password-123")
    IdentityProfile.objects.create(user=user)
    client = APIClient(enforce_csrf_checks=True)
    csrf = client.get("/api/v1/auth/csrf/").data["csrf_token"]

    with override_settings(
        LOGIN_THROTTLE_ACCOUNT_IP_MAX_ATTEMPTS=2,
        LOGIN_THROTTLE_IP_MAX_ATTEMPTS=10,
        LOGIN_THROTTLE_LOCKOUT_SECONDS=120,
    ):
        for _ in range(2):
            response = client.post(
                "/api/v1/auth/login/",
                {"username": "doctor", "password": "Wrong-password-123"},
                format="json",
                HTTP_X_CSRFTOKEN=csrf,
            )
            assert response.status_code == 401

        blocked = client.post(
            "/api/v1/auth/login/",
            {"username": "doctor", "password": "Strong-test-password-123"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )

    assert blocked.status_code == 429
    assert int(blocked["Retry-After"]) > 0


@pytest.mark.django_db
def test_login_is_throttled_after_five_failed_attempts_from_same_source() -> None:
    User.objects.create_user(username="doctor", password="Strong-test-password-123")
    IdentityProfile.objects.create(user=User.objects.get(username="doctor"))
    client = APIClient(enforce_csrf_checks=True)
    csrf = client.get("/api/v1/auth/csrf/").data["csrf_token"]

    for _ in range(5):
        response = client.post(
            "/api/v1/auth/login/",
            {"username": "doctor", "password": "Wrong-password-123"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        assert response.status_code == 401

    assert LoginThrottle.objects.filter(bucket_type="account_ip", failed_attempts=5).exists()
    assert AuditEvent.objects.filter(action="identity.login.throttled").count() == 1

    blocked = client.post(
        "/api/v1/auth/login/",
        {"username": "doctor", "password": "Strong-test-password-123"},
        format="json",
        HTTP_X_CSRFTOKEN=csrf,
    )
    assert blocked.status_code == 429
    assert int(blocked["Retry-After"]) > 0
    assert AuditEvent.objects.filter(action="identity.login.throttled").count() == 1


@pytest.mark.django_db
def test_successful_login_clears_throttle_buckets() -> None:
    user = User.objects.create_user(username="doctor", password="Strong-test-password-123")
    IdentityProfile.objects.create(user=user)
    client = APIClient(enforce_csrf_checks=True)
    csrf = client.get("/api/v1/auth/csrf/").data["csrf_token"]

    failed = client.post(
        "/api/v1/auth/login/",
        {"username": "doctor", "password": "Wrong-password-123"},
        format="json",
        HTTP_X_CSRFTOKEN=csrf,
    )
    assert failed.status_code == 401
    assert LoginThrottle.objects.exists()

    success = client.post(
        "/api/v1/auth/login/",
        {"username": "doctor", "password": "Strong-test-password-123"},
        format="json",
        HTTP_X_CSRFTOKEN=csrf,
    )
    assert success.status_code == 200
    assert not LoginThrottle.objects.exists()
