import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from rest_framework.test import APIClient

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role

User = get_user_model()


def _user_with_permission(username: str, permission_code: str) -> tuple[object, APIClient]:
    user = User.objects.create_user(username=username, password="Strong-test-password-123")
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(code=f"{username}_role", name=f"{username} role")
    role.permissions.add(PermissionCode.objects.get(code=permission_code))
    profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    return user, client


@pytest.mark.django_db
def test_login_and_logout_are_audited() -> None:
    user = User.objects.create_user(username="audited_user", password="Strong-test-password-123")
    IdentityProfile.objects.create(user=user)
    client = APIClient(enforce_csrf_checks=True)
    csrf = client.get("/api/v1/auth/csrf/").data["csrf_token"]

    login_response = client.post(
        "/api/v1/auth/login/",
        {"username": "audited_user", "password": "Strong-test-password-123"},
        format="json",
        HTTP_X_CSRFTOKEN=csrf,
    )
    assert login_response.status_code == 200
    assert AuditEvent.objects.filter(
        actor=user, action="identity.login.succeeded", outcome="success"
    ).exists()

    csrf = client.get("/api/v1/auth/csrf/").data["csrf_token"]
    logout_response = client.post("/api/v1/auth/logout/", {}, format="json", HTTP_X_CSRFTOKEN=csrf)
    assert logout_response.status_code == 204
    assert AuditEvent.objects.filter(actor=user, action="identity.logout").exists()


@pytest.mark.django_db
def test_failed_login_is_audited_without_credentials() -> None:
    client = APIClient(enforce_csrf_checks=True)
    csrf = client.get("/api/v1/auth/csrf/").data["csrf_token"]

    response = client.post(
        "/api/v1/auth/login/",
        {"username": "unknown-account", "password": "Never-store-this-password"},
        format="json",
        HTTP_X_CSRFTOKEN=csrf,
    )

    assert response.status_code == 401
    event = AuditEvent.objects.get(action="identity.login.failed")
    assert event.actor_id is None
    assert event.outcome == AuditEvent.Outcome.FAILURE
    assert "unknown-account" not in event.description
    assert "Never-store-this-password" not in event.description
    assert event.before_data is None
    assert event.after_data is None


@pytest.mark.django_db
def test_user_creation_and_lock_are_audited_without_password_data() -> None:
    _, admin_client = _user_with_permission("audit_admin", "users.manage")
    created = admin_client.post(
        "/api/v1/admin/identity/users/",
        {"username": "audited_staff", "password": "Another-Strong-password-456"},
        format="json",
    )
    assert created.status_code == 201
    target = User.objects.get(username="audited_staff")

    locked = admin_client.post(f"/api/v1/admin/identity/users/{target.pk}/lock/", {}, format="json")
    assert locked.status_code == 200

    create_event = AuditEvent.objects.get(action="identity.user.created", object_id=str(target.pk))
    lock_event = AuditEvent.objects.get(action="identity.user.lock", object_id=str(target.pk))
    assert create_event.after_data == {"username": "audited_staff", "is_active": True}
    assert lock_event.before_data == {"account_status": "active"}
    assert lock_event.after_data == {"account_status": "locked"}
    assert "password" not in str(create_event.after_data).lower()


@pytest.mark.django_db
def test_audit_list_requires_permission_and_supports_filters() -> None:
    _, denied_client = _user_with_permission("ordinary_audit_user", "patients.read")
    denied = denied_client.get("/api/v1/admin/audit/events/")
    assert denied.status_code == 403

    _, audit_client = _user_with_permission("audit_reader", "audit.read")
    record_event(
        action="identity.login.failed",
        module="identity",
        outcome=AuditEvent.Outcome.FAILURE,
        description="Credential authentication failed.",
    )
    record_event(action="clinic.updated", module="clinic", object_type="clinic", object_id="7")

    response = audit_client.get(
        "/api/v1/admin/audit/events/?module=identity&action=identity.login.failed"
    )
    assert response.status_code == 200
    assert response.data["count"] == 1
    assert response.data["results"][0]["action"] == "identity.login.failed"
    assert response.data["results"][0]["outcome"] == "failure"


@pytest.mark.django_db
def test_audit_events_cannot_be_updated_or_deleted() -> None:
    event = record_event(action="identity.test", module="identity")

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            AuditEvent.objects.filter(pk=event.pk).update(description="tampered")

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            AuditEvent.objects.filter(pk=event.pk).delete()

    assert AuditEvent.objects.filter(pk=event.pk).exists()


@pytest.mark.django_db
def test_reception_cannot_access_administrative_audit_events():
    actor, client = _user_with_permission("limited_activity", "audit.read")
    role = Role.objects.create(code="receptionist", name="Reception")
    role.permissions.add(
        *PermissionCode.objects.filter(
            code__in=[
                "finance.patient_payment.history",
                "treatments.insurance_only.read",
                "finance.reports",
            ]
        )
    )
    actor.identity_profile.roles.add(role)
    for code in (
        "finance.patient_payment.history",
        "treatments.insurance_only.read",
        "finance.reports",
    ):
        assert not actor.has_perm(code)
    for index in range(12):
        AuditEvent.objects.create(actor=actor, module="patients", action=f"test.{index}")
    AuditEvent.objects.create(module="patients", action="other")
    path = "/api/v1/admin/audit/events/"
    assert not actor.has_perm("audit.read")
    for params in ({"page_size": 50}, {"page": 2}, {"action": "test.0"}, {"action": "other"}):
        assert client.get(path, params).status_code == 403
