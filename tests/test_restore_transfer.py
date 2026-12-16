import base64
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from scripts.vendor.license_issuer import issue_artifact
from scripts.vendor.restore_transfer_issuer import issue_restore_approval
from scripts.vendor.revocation_issuer import issue_snapshot

from dr_saadat.apps.backup.restore_transfer import RestoreTransferInputs, verify_restored_transfer
from dr_saadat.apps.clinic.license_artifact import LicenseArtifactError, verify_license_artifact


def test_transfer_preflight_binds_archive_and_both_installations() -> None:
    key = Ed25519PrivateKey.generate()
    keys = {"test": key.public_key().public_bytes_raw()}
    now = datetime(2026, 12, 9, tzinfo=UTC)
    source, destination = uuid4(), uuid4()
    source_license, destination_license = [
        issue_artifact(
            key,
            key_id="test",
            installation_id=identity,
            issued_at=now,
            not_before=now,
            expires_at=now + timedelta(days=365),
            offline_valid_until=now + timedelta(days=365),
            features=["all"],
        )
        for identity in (source, destination)
    ]
    old = verify_license_artifact(
        source_license,
        public_keys=keys,
        expected_product="dr-saadat",
        expected_installation_id=source,
        effective_time=now,
    )
    state = {
        "record": {
            "artifact": base64.b64encode(source_license).decode("ascii"),
            "license_id": str(old.license_id),
            "digest": old.payload_digest,
            "seen": {str(old.license_id): old.payload_digest},
        }
    }
    snapshot = issue_snapshot(
        key,
        key_id="test",
        version=1,
        issued_at=now,
        valid_until=now + timedelta(days=365),
        revoked_ids=[old.license_id],
        maximum_lifetime=timedelta(days=365),
    )
    approval = issue_restore_approval(
        key,
        key_id="test",
        source_id=source,
        source_artifact=source_license,
        destination_id=destination,
        destination_artifact=destination_license,
        revocations=snapshot,
        backup_sha256="a" * 64,
        now=now,
        lifetime=timedelta(hours=1),
        revocation_maximum_lifetime=timedelta(days=365),
    )
    inputs = RestoreTransferInputs(
        approval,
        destination_license,
        snapshot,
        keys,
        destination,
        now,
        timedelta(days=365),
    )

    def check(value: RestoreTransferInputs, digest: str = "a" * 64) -> None:
        verify_restored_transfer(
            inputs=value, source_id=source, source_state=state, backup_sha256=digest
        )

    check(inputs)
    with pytest.raises(LicenseArtifactError, match="transfer_backup_binding_mismatch"):
        check(inputs, "b" * 64)
    with pytest.raises(LicenseArtifactError, match="binding_mismatch"):
        check(replace(inputs, destination_id=uuid4()))
    with pytest.raises(LicenseArtifactError, match="transfer_outside_validity"):
        check(replace(inputs, effective_time=now + timedelta(hours=1)))
    unrevoked = issue_snapshot(
        key,
        key_id="test",
        version=1,
        issued_at=now,
        valid_until=now + timedelta(days=365),
        revoked_ids=[],
        maximum_lifetime=timedelta(days=365),
    )
    with pytest.raises(LicenseArtifactError, match="restore_source_not_revoked"):
        check(replace(inputs, revocations=unrevoked))
    with pytest.raises(LicenseArtifactError, match="restore_source_license_state_invalid"):
        verify_restored_transfer(
            inputs=inputs,
            source_id=source,
            source_state=None,
            backup_sha256="a" * 64,
        )
