from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from scripts.vendor.license_issuer import REPO_ROOT, _private_path, _write_new, issue_artifact

from dr_saadat.apps.clinic.license_artifact import (
    LicenseArtifactError,
    verify_license_artifact,
)


def test_vendor_artifact_matches_host_verifier() -> None:
    key = Ed25519PrivateKey.generate()
    installation = uuid4()
    now = datetime(2026, 12, 9, tzinfo=UTC)
    artifact = issue_artifact(
        key,
        key_id="vendor-test",
        installation_id=installation,
        issued_at=now,
        not_before=now,
        expires_at=now + timedelta(days=30),
        offline_valid_until=now + timedelta(days=10),
        features=["patients", "finance"],
    )
    verified = verify_license_artifact(
        artifact,
        public_keys={"vendor-test": key.public_key().public_bytes_raw()},
        expected_product="dr-saadat",
        expected_installation_id=installation,
        effective_time=now,
    )
    assert verified.features == frozenset({"patients", "finance"})
    assert verified.offline_valid_until == now + timedelta(days=10)
    with pytest.raises(LicenseArtifactError, match="^binding_mismatch$"):
        verify_license_artifact(
            artifact,
            public_keys={"vendor-test": key.public_key().public_bytes_raw()},
            expected_product="dr-saadat",
            expected_installation_id=uuid4(),
            effective_time=now,
        )


def test_issuer_refuses_invalid_signed_window() -> None:
    now = datetime(2026, 12, 9, tzinfo=UTC)
    with pytest.raises(LicenseArtifactError, match="^invalid_time_window$"):
        issue_artifact(
            Ed25519PrivateKey.generate(),
            key_id="vendor-test",
            installation_id=uuid4(),
            issued_at=now,
            not_before=now,
            expires_at=now + timedelta(days=1),
            offline_valid_until=now + timedelta(days=2),
            features=["patients"],
        )


def test_private_key_cannot_be_stored_in_checkout() -> None:
    with pytest.raises(ValueError, match="outside the repository"):
        _private_path(REPO_ROOT / "secrets" / "vendor.pem")


def test_existing_key_or_artifact_is_not_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "artifact.json"
    _write_new(path, b"original")
    with pytest.raises(FileExistsError):
        _write_new(path, b"replacement")
    assert path.read_bytes() == b"original"
