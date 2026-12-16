import base64
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.contrib.auth import get_user_model
from django.utils import timezone

from dr_saadat.apps.clinic.license_anchor import LicenseAnchor
from dr_saadat.apps.clinic.license_artifact import LicenseArtifactError
from dr_saadat.apps.clinic.license_host import check_host_license
from dr_saadat.apps.clinic.models import Installation, ManagerRecoveryReceipt
from dr_saadat.apps.clinic.recovery_artifact import verify_manager_recovery
from dr_saadat.apps.clinic.recovery_service import recover_existing_manager
from dr_saadat.apps.identity.models import IdentityProfile, Role

NOW = datetime(2026, 12, 9, 12, tzinfo=UTC)
LIFETIME = timedelta(minutes=10)
NEW_PASSWORD = "Strong-New-Clinic-Password-592!"


def sign(payload: dict[str, object], key: Ed25519PrivateKey) -> bytes:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return json.dumps(
        {
            "algorithm": "Ed25519",
            "payload": payload,
            "signature": base64.b64encode(key.sign(canonical.encode("ascii"))).decode(),
        }
    ).encode()


def recovery_payload(installation_id: str, user_id: int = 1) -> dict[str, object]:
    return {
        "schema_version": 1,
        "product": "dr-saadat",
        "action": "manager_password_reset",
        "key_id": "recovery-test",
        "installation_id": installation_id,
        "nonce": str(uuid4()),
        "issued_at": "2026-12-09T12:00:00Z",
        "expires_at": "2026-12-09T12:05:00Z",
        "support_case": "case-test",
        "user_id": user_id,
        "username": "clinic_manager",
    }


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("action", "activate_license", "invalid_recovery_scope"),
        ("user_id", True, "invalid_recovery_target"),
        ("expires_at", "2026-12-09T12:30:00Z", "invalid_recovery_window"),
        ("expires_at", "2026-12-09T12:00:00Z", "invalid_recovery_window"),
        ("installation_id", str(uuid4()), "binding_mismatch"),
    ],
)
def test_recovery_rejects_wrong_scope_or_binding(field: str, value: object, reason: str) -> None:
    installation = uuid4()
    key = Ed25519PrivateKey.generate()
    payload = recovery_payload(str(installation))
    payload[field] = value
    with pytest.raises(LicenseArtifactError, match=f"^{reason}$"):
        verify_manager_recovery(
            sign(payload, key),
            public_keys={"recovery-test": key.public_key().public_bytes_raw()},
            installation_id=installation,
            effective_time=NOW,
            maximum_lifetime=LIFETIME,
        )


def test_recovery_rejects_wrong_signature_and_expiry() -> None:
    installation = uuid4()
    key = Ed25519PrivateKey.generate()
    artifact = sign(recovery_payload(str(installation)), key)
    with pytest.raises(LicenseArtifactError, match="^invalid_signature$"):
        verify_manager_recovery(
            artifact,
            public_keys={
                "recovery-test": Ed25519PrivateKey.generate().public_key().public_bytes_raw()
            },
            installation_id=installation,
            effective_time=NOW,
            maximum_lifetime=LIFETIME,
        )
    with pytest.raises(LicenseArtifactError, match="^recovery_outside_validity$"):
        verify_manager_recovery(
            artifact,
            public_keys={"recovery-test": key.public_key().public_bytes_raw()},
            installation_id=installation,
            effective_time=NOW + timedelta(minutes=5),
            maximum_lifetime=LIFETIME,
        )


@pytest.mark.django_db
def test_recovery_is_single_use_and_never_grants_new_license_or_role(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    installation = Installation.objects.create(setup_state="complete")
    user = get_user_model().objects.create_user(
        username="clinic_manager", password="Original-Clinic-Password-352!"
    )
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.get(code="manager")
    recovery_key = Ed25519PrivateKey.generate()
    vendor_key = Ed25519PrivateKey.generate()
    monkeypatch.setattr(timezone, "now", lambda: NOW)
    monkeypatch.setenv(
        "DR_LICENSE_PUBLIC_KEYS",
        json.dumps(
            {"license-test": base64.b64encode(vendor_key.public_key().public_bytes_raw()).decode()}
        ),
    )
    monkeypatch.setenv("DR_LICENSE_STATE_KEY", base64.b64encode(b"l" * 32).decode())
    anchor_path = tmp_path / "license.anchor"
    LicenseAnchor(anchor_path, b"l" * 32).initialize(installation.installation_id)
    monkeypatch.setenv("DR_LICENSE_ANCHOR_PATH", str(anchor_path))
    monkeypatch.setenv("DR_LICENSE_CLOCK_TOLERANCE_SECONDS", "0")
    monkeypatch.setenv("DR_LICENSE_REVOCATION_MAX_SECONDS", "2678400")
    anchor_path.with_name("revocations.json").write_bytes(
        sign(
            {
                "schema_version": 1,
                "product": "dr-saadat",
                "action": "license_revocation_snapshot",
                "key_id": "license-test",
                "version": 1,
                "issued_at": "2026-12-01T00:00:00Z",
                "valid_until": "2026-12-31T00:00:00Z",
                "revoked_license_ids": [],
            },
            vendor_key,
        )
    )

    artifact = sign(recovery_payload(str(installation.installation_id), user.pk), recovery_key)

    def recover(password: str) -> None:
        recover_existing_manager(
            artifact,
            password,
            recovery_public_keys={"recovery-test": recovery_key.public_key().public_bytes_raw()},
            maximum_lifetime=LIFETIME,
        )

    with pytest.raises(LicenseArtifactError, match="^activation_required$"):
        recover(NEW_PASSWORD)
    assert not ManagerRecoveryReceipt.objects.exists()

    license_payload = {
        "schema_version": 1,
        "product": "dr-saadat",
        "license_id": str(uuid4()),
        "key_id": "license-test",
        "installation_id": str(installation.installation_id),
        "issued_at": "2026-12-01T00:00:00Z",
        "not_before": "2026-12-01T00:00:00Z",
        "expires_at": "2027-01-01T00:00:00Z",
        "offline_valid_until": "2026-12-20T00:00:00Z",
        "features": ["patients"],
    }
    licensed = check_host_license(sign(license_payload, vendor_key))
    with pytest.raises(LicenseArtifactError, match="^recovery_target_unavailable$"):
        recover(NEW_PASSWORD)
    assert not ManagerRecoveryReceipt.objects.exists()
    profile.roles.add(role)
    old_hash = user.get_session_auth_hash()
    with pytest.raises(LicenseArtifactError, match="^invalid_new_password$"):
        recover("12345678")
    assert not ManagerRecoveryReceipt.objects.exists()
    recover(NEW_PASSWORD)
    user.refresh_from_db()
    assert user.check_password(NEW_PASSWORD)
    assert user.get_session_auth_hash() != old_hash
    assert not user.is_superuser and not user.is_staff
    assert list(profile.roles.values_list("code", flat=True)) == ["manager"]
    assert check_host_license() == licensed
    assert ManagerRecoveryReceipt.objects.count() == 1
    with pytest.raises(LicenseArtifactError, match="^recovery_already_consumed$"):
        recover("Another-Strong-Clinic-Password-135!")
    user.refresh_from_db()
    assert user.check_password(NEW_PASSWORD)
