import base64
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.utils import timezone

from dr_saadat.apps.clinic.license_anchor import LicenseAnchor
from dr_saadat.apps.clinic.license_artifact import LicenseArtifactError, VerifiedLicense
from dr_saadat.apps.clinic.license_state import accept_or_check_license
from dr_saadat.apps.clinic.models import Installation


def test_anchor_binds_installation_and_host_key(tmp_path: Path) -> None:
    installation = uuid4()
    path = tmp_path / "license.anchor"
    anchor = LicenseAnchor(path, b"a" * 32)
    anchor.initialize(installation)
    anchor.assert_matches(installation, None)
    with pytest.raises(LicenseArtifactError, match="^anchor_state_mismatch$"):
        anchor.assert_matches(uuid4(), None)
    with pytest.raises(LicenseArtifactError, match="^anchor_state_mismatch$"):
        LicenseAnchor(path, b"b" * 32).assert_matches(installation, None)
    with pytest.raises(LicenseArtifactError, match="^anchor_initialization_failed$"):
        anchor.initialize(installation)
    anchor.assert_matches(installation, None)


@pytest.mark.django_db
def test_restored_database_and_deleted_anchor_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installation = Installation.objects.create()
    key = Ed25519PrivateKey.generate()
    now = datetime(2026, 12, 9, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: now)
    path = tmp_path / "license.anchor"
    anchor = LicenseAnchor(path, b"k" * 32)
    anchor.initialize(installation.installation_id)
    payload = {
        "schema_version": 1,
        "product": "dr-saadat",
        "license_id": str(uuid4()),
        "key_id": "test-key",
        "installation_id": str(installation.installation_id),
        "issued_at": "2026-12-01T00:00:00Z",
        "not_before": "2026-12-01T00:00:00Z",
        "expires_at": "2027-01-01T00:00:00Z",
        "offline_valid_until": "2026-12-20T00:00:00Z",
        "features": ["patients"],
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    artifact = json.dumps(
        {
            "algorithm": "Ed25519",
            "payload": payload,
            "signature": base64.b64encode(key.sign(canonical.encode("ascii"))).decode(),
        }
    ).encode()

    def check(value: bytes | None = None) -> VerifiedLicense:
        return accept_or_check_license(
            public_keys={"test-key": key.public_key().public_bytes_raw()},
            state_key=b"k" * 32,
            expected_product="dr-saadat",
            clock_tolerance=timedelta(0),
            artifact=value,
            anchor=anchor,
        )

    accepted = check(artifact)
    installation.refresh_from_db()
    old_state = installation.license_state
    assert check() == accepted
    monkeypatch.setattr(timezone, "now", lambda: now + timedelta(days=1))
    assert check() == accepted
    installation.refresh_from_db()
    current_state = installation.license_state
    Installation.objects.filter(pk=installation.pk).update(license_state=old_state)
    with pytest.raises(LicenseArtifactError, match="^anchor_state_mismatch$"):
        check()
    Installation.objects.filter(pk=installation.pk).update(
        license_state=None, license_ever_activated=False
    )
    with pytest.raises(LicenseArtifactError, match="^anchor_state_mismatch$"):
        check(artifact)
    Installation.objects.filter(pk=installation.pk).update(
        license_state=current_state, license_ever_activated=True
    )
    assert check() == accepted
    path.unlink()
    with pytest.raises(LicenseArtifactError, match="^anchor_missing_or_corrupt$"):
        check()


def test_modified_anchor_is_rejected(tmp_path: Path) -> None:
    installation = uuid4()
    path = tmp_path / "license.anchor"
    anchor = LicenseAnchor(path, b"a" * 32)
    anchor.initialize(installation)
    path.write_bytes(b"not-json")
    with pytest.raises(LicenseArtifactError, match="^anchor_missing_or_corrupt$"):
        anchor.assert_matches(installation, None)
