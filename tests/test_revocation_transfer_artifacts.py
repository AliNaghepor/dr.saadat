import base64
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from dr_saadat.apps.clinic.license_artifact import LicenseArtifactError
from dr_saadat.apps.clinic.revocation_artifact import (
    VerifiedRevocationSnapshot,
    verify_revocation_snapshot,
)
from dr_saadat.apps.clinic.transfer_artifact import verify_transfer

NOW = datetime(2026, 12, 9, 12, tzinfo=UTC)
LIFETIME = timedelta(minutes=10)


def signed(payload: dict[str, object], key: Ed25519PrivateKey) -> bytes:
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("ascii")
    return json.dumps(
        {
            "algorithm": "Ed25519",
            "payload": payload,
            "signature": base64.b64encode(key.sign(canonical)).decode("ascii"),
        }
    ).encode("utf-8")


def test_revocation_version_is_monotonic_and_entries_cannot_disappear() -> None:
    key = Ed25519PrivateKey.generate()
    revoked = uuid4()
    payload: dict[str, object] = {
        "schema_version": 1,
        "product": "dr-saadat",
        "action": "license_revocation_snapshot",
        "key_id": "test-key",
        "version": 1,
        "issued_at": "2026-12-09T12:00:00Z",
        "valid_until": "2026-12-09T12:05:00Z",
        "revoked_license_ids": [str(revoked)],
    }

    def check(
        value: dict[str, object],
        previous: VerifiedRevocationSnapshot | None = None,
        now: datetime = NOW,
    ) -> VerifiedRevocationSnapshot:
        return verify_revocation_snapshot(
            signed(value, key),
            public_keys={"test-key": key.public_key().public_bytes_raw()},
            effective_time=now,
            maximum_lifetime=LIFETIME,
            previous=previous,
        )

    first = check(payload)
    assert check(payload, first) == first
    with pytest.raises(LicenseArtifactError, match="^license_revoked$"):
        first.require_unrevoked(revoked)
    first.require_unrevoked(uuid4())
    second_payload = {
        **payload,
        "version": 2,
        "revoked_license_ids": [str(revoked), str(uuid4())],
    }
    second = check(second_payload, first)
    with pytest.raises(LicenseArtifactError, match="^stale_revocation_snapshot$"):
        check(payload, second)
    with pytest.raises(LicenseArtifactError, match="^revocation_version_conflict$"):
        check({**payload, "revoked_license_ids": []}, first)
    with pytest.raises(LicenseArtifactError, match="^revocation_entries_removed$"):
        check({**second_payload, "version": 3, "revoked_license_ids": []}, second)
    with pytest.raises(LicenseArtifactError, match="^revocation_outside_validity$"):
        check(payload, first, NOW + timedelta(minutes=5))
    with pytest.raises(LicenseArtifactError, match="^invalid_revocation_window$"):
        check({**payload, "valid_until": "2026-12-09T12:30:00Z"})
    with pytest.raises(LicenseArtifactError, match="^duplicate_revocation_entry$"):
        check({**payload, "revoked_license_ids": [str(revoked), str(revoked)]})
    with pytest.raises(LicenseArtifactError, match="^invalid_signature$"):
        verify_revocation_snapshot(
            signed(payload, key),
            public_keys={"test-key": Ed25519PrivateKey.generate().public_key().public_bytes_raw()},
            effective_time=NOW,
            maximum_lifetime=LIFETIME,
        )


def test_transfer_cannot_change_source_destination_or_entitlement() -> None:
    key = Ed25519PrivateKey.generate()
    source = uuid4()
    destination = uuid4()
    old_license = uuid4()
    new_license = uuid4()
    transfer_id = uuid4()
    payload: dict[str, object] = {
        "schema_version": 1,
        "product": "dr-saadat",
        "action": "license_transfer",
        "key_id": "test-key",
        "transfer_id": str(transfer_id),
        "source_installation_id": str(source),
        "source_license_id": str(old_license),
        "destination_installation_id": str(destination),
        "destination_license_id": str(new_license),
        "issued_at": "2026-12-09T12:00:00Z",
        "expires_at": "2026-12-09T12:05:00Z",
    }

    def check(value: dict[str, object], now: datetime = NOW) -> None:
        verified = verify_transfer(
            signed(value, key),
            public_keys={"test-key": key.public_key().public_bytes_raw()},
            source_installation_id=source,
            source_license_id=old_license,
            destination_installation_id=destination,
            destination_license_id=new_license,
            effective_time=now,
            maximum_lifetime=LIFETIME,
        )
        assert verified.transfer_id == transfer_id

    check(payload)
    for field in (
        "source_installation_id",
        "source_license_id",
        "destination_installation_id",
        "destination_license_id",
    ):
        with pytest.raises(LicenseArtifactError, match="^transfer_binding_mismatch$"):
            check({**payload, field: str(uuid4())})
    with pytest.raises(LicenseArtifactError, match="^invalid_transfer_claims$"):
        check({**payload, "features": ["all"]})
    with pytest.raises(LicenseArtifactError, match="^invalid_transfer_scope$"):
        check({**payload, "action": "activate_license"})
    with pytest.raises(LicenseArtifactError, match="^transfer_outside_validity$"):
        check(payload, NOW + timedelta(minutes=5))
    with pytest.raises(LicenseArtifactError, match="^invalid_transfer_window$"):
        check({**payload, "expires_at": "2026-12-09T12:30:00Z"})
    with pytest.raises(LicenseArtifactError, match="^invalid_signature$"):
        verify_transfer(
            signed(payload, key),
            public_keys={"test-key": Ed25519PrivateKey.generate().public_key().public_bytes_raw()},
            source_installation_id=source,
            source_license_id=old_license,
            destination_installation_id=destination,
            destination_license_id=new_license,
            effective_time=NOW,
            maximum_lifetime=LIFETIME,
        )
