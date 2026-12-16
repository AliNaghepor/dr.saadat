"""PostgreSQL acceptance: expiry is not a permission grant."""

import base64
import json
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.contrib.auth import get_user_model
from django.test import Client, override_settings
from django.utils import timezone
from scripts.vendor.license_issuer import issue_artifact
from scripts.vendor.revocation_issuer import issue_snapshot

from dr_saadat.apps.clinic.license_anchor import LicenseAnchor
from dr_saadat.apps.clinic.license_host import check_host_license
from dr_saadat.apps.clinic.models import Installation
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.patients.models import Patient
from dr_saadat.config.settings import MIDDLEWARE


@pytest.mark.django_db(transaction=True)
def test_expired_authorization_preserves_read_permissions_not_writes(tmp_path, monkeypatch):
    installation = Installation.objects.create(setup_state="complete")
    user = get_user_model().objects.create_user(username="reader")
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(code="reader", name="Reader")
    permission, _ = PermissionCode.objects.get_or_create(
        code="patients.read", defaults={"description": "Read patients"}
    )
    role.permissions.add(permission)
    # Transactional tests can run after a database flush, which removes rows
    # originally seeded by data migrations. Build the permission fixture explicitly.
    codes = (
        "finance.view_installment_plan",
        "finance.create_installment_plan",
        "finance.view_zero_receipt",
        "finance.create_zero_receipt",
        "finance.apply_patient_discount",
        "treatments.lab.read",
        "treatments.lab.create",
    )
    for code in codes:
        permission, _ = PermissionCode.objects.update_or_create(
            code=code,
            defaults={"description": code, "is_active": True},
        )
        role.permissions.add(permission)
    profile.roles.add(role)
    for code in codes:
        assert user.has_perm(code), f"Missing test fixture permission: {code}"
    patient = Patient.objects.create(
        file_number="00000001",
        alternate_identifier="LICENSE-READ-ONLY",
        first_name="Test",
        last_name="Patient",
        created_by=user,
        updated_by=user,
    )

    now = datetime(2026, 12, 9, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: now)
    key = Ed25519PrivateKey.generate()
    anchor_path = tmp_path / "state.json"
    state_key = b"q" * 32
    LicenseAnchor(anchor_path, state_key).initialize(installation.installation_id)
    monkeypatch.setenv("DR_LICENSE_ANCHOR_PATH", str(anchor_path))
    monkeypatch.setenv("DR_LICENSE_STATE_KEY", base64.b64encode(state_key).decode())
    monkeypatch.setenv(
        "DR_LICENSE_PUBLIC_KEYS",
        json.dumps({"test": base64.b64encode(key.public_key().public_bytes_raw()).decode()}),
    )
    monkeypatch.setenv("DR_LICENSE_CLOCK_TOLERANCE_SECONDS", "0")
    monkeypatch.setenv("DR_LICENSE_REVOCATION_MAX_SECONDS", "31536000")
    deadline = now + timedelta(days=365)
    snapshot = issue_snapshot(
        key,
        key_id="test",
        version=1,
        issued_at=now,
        valid_until=deadline,
        revoked_ids=[],
        maximum_lifetime=timedelta(days=365),
    )
    snapshot_path = anchor_path.with_name("revocations.json")
    snapshot_path.write_bytes(snapshot)
    artifact = issue_artifact(
        key,
        key_id="test",
        installation_id=installation.installation_id,
        issued_at=now,
        not_before=now,
        expires_at=deadline + timedelta(days=1),
        offline_valid_until=deadline,
        features=["patients"],
    )
    accepted = check_host_license(artifact)
    monkeypatch.setattr(timezone, "now", lambda: deadline)

    with override_settings(MIDDLEWARE=MIDDLEWARE):
        client = Client()
        status = client.get("/api/v1/license/status/").json()
        assert status["licensed"] is False
        assert status["read_only"] is True
        assert client.get("/api/v1/patients/").status_code == 401
        client.force_login(user)
        assert client.get("/api/v1/patients/").status_code == 200
        patient_base = f"/api/v1/patients/{patient.pk}/"
        for path in (
            patient_base + "installments/",
            patient_base + "zero-receipts/",
            "/api/v1/treatments/laboratory-orders/",
        ):
            response = client.get(path)
            assert response.status_code == 200, (path, response.content)
        for path in (
            patient_base + "installments/create/",
            patient_base + "zero-receipts/",
            patient_base + "discounts/",
            "/api/v1/treatments/laboratory-orders/",
        ):
            response = client.post(path, {}, content_type="application/json")
            assert response.status_code == 403
            assert response.json()["error"]["code"] == "LICENSE_READ_ONLY"
        for path, method, data in (
            ("/api/v1/auth/preferences/", client.patch, {"theme": "dark"}),
            ("/api/v1/treatments/preferences/dental-notation/", client.put, {"notation": "palmer"}),
        ):
            assert client.get(path).status_code == 200
            refusal = method(path, data, content_type="application/json")
            assert refusal.status_code == 403
            assert refusal.json()["error"]["code"] == "LICENSE_READ_ONLY"
        logo_write = client.patch(
            "/api/v1/clinic/profile/", {"logo": {"remove": True}}, content_type="application/json"
        )
        assert logo_write.status_code == 403
        assert logo_write.json()["error"]["code"] == "LICENSE_READ_ONLY"
        profile.refresh_from_db()
        assert profile.theme == "royal-navy"
        denied = client.post("/api/v1/patients/", {}, content_type="application/json")
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "LICENSE_READ_ONLY"
        assert client.get("/api/v1/workdays/current/").status_code == 403
        assert client.get("/api/v1/finance/patient-payments/").status_code == 403
        snapshot_path.write_bytes(
            issue_snapshot(
                key,
                key_id="test",
                version=2,
                issued_at=deadline,
                valid_until=deadline + timedelta(days=1),
                revoked_ids=[accepted.license_id],
                maximum_lifetime=timedelta(days=365),
                previous_artifact=snapshot,
            )
        )
        status = client.get("/api/v1/license/status/").json()
        assert status["reason"] == "license_revoked"
        assert not status.get("read_only", False)
        assert client.get("/api/v1/patients/").status_code == 403


@pytest.mark.django_db(transaction=True)
def test_annual_renewal_after_expiry_preserves_installation_and_patient_data(tmp_path, monkeypatch):
    from django.core.management import call_command
    from scripts.vendor.annual_license_issuer import annual_pair

    installation = Installation.objects.create(setup_state="complete")
    owner = get_user_model().objects.create_superuser(username="annual-renewal-owner")
    patient = Patient.objects.create(
        file_number="00000001",
        alternate_identifier="ANNUAL-RENEWAL",
        first_name="Existing",
        last_name="Patient",
        created_by=owner,
        updated_by=owner,
    )
    start = datetime(2026, 12, 9, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: start)
    key = Ed25519PrivateKey.generate()
    anchor_path = tmp_path / "state.json"
    state_key = b"a" * 32
    LicenseAnchor(anchor_path, state_key).initialize(installation.installation_id)
    monkeypatch.setenv("DR_LICENSE_ANCHOR_PATH", str(anchor_path))
    monkeypatch.setenv("DR_LICENSE_STATE_KEY", base64.b64encode(state_key).decode())
    monkeypatch.setenv(
        "DR_LICENSE_PUBLIC_KEYS",
        json.dumps({"test": base64.b64encode(key.public_key().public_bytes_raw()).decode()}),
    )
    monkeypatch.setenv("DR_LICENSE_CLOCK_TOLERANCE_SECONDS", "0")
    monkeypatch.setenv("DR_LICENSE_REVOCATION_MAX_SECONDS", "31536000")
    common = dict(
        key_id="test",
        installation_id=installation.installation_id,
        reference="existing-sale",
        features=["patients"],
    )
    license_bytes, snapshot = annual_pair(
        key,
        **common,
        now=start,
        previous=None,
        additional_revoked_ids=[],
    )
    source = tmp_path / "vendor-snapshot.json"
    source.write_bytes(snapshot)
    call_command("import_revocation_snapshot", file=source)
    check_host_license(license_bytes)
    deadline = start + timedelta(days=365)
    monkeypatch.setattr(timezone, "now", lambda: deadline)
    assert check_host_license(allow_expired_for_read_only=True).read_only
    with override_settings(MIDDLEWARE=MIDDLEWARE):
        client = Client()
        status = client.get("/api/v1/license/status/").json()
        assert status["license_offline_valid_until"] == status["revocation_valid_until"]
        assert status["days_remaining"] == 0
        client.force_login(owner)
        assert client.get("/api/v1/patients/").status_code == 200
        assert (
            client.post("/api/v1/patients/", {}, content_type="application/json").json()["error"][
                "code"
            ]
            == "LICENSE_READ_ONLY"
        )
        renewal, next_snapshot = annual_pair(
            key,
            **common,
            now=deadline,
            previous=snapshot,
            additional_revoked_ids=[],
        )
        source.write_bytes(next_snapshot)
        call_command("import_revocation_snapshot", file=source)
        assert check_host_license(allow_expired_for_read_only=True).read_only
        check_host_license(renewal)
        status = client.get("/api/v1/license/status/").json()
        assert status["licensed"] is True and status["read_only"] is False
        assert status["days_remaining"] == 365
        response = client.post("/api/v1/patients/", {}, content_type="application/json")
        assert response.status_code == 400  # Validation reached, no license denial.
        assert Patient.objects.filter(pk=patient.pk).exists()
        assert Installation.objects.get().installation_id == installation.installation_id
