"""Acceptance tests for signed snapshot import and rollback rejection."""

import base64
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone
from scripts.vendor.revocation_issuer import issue_snapshot

from dr_saadat.apps.clinic.license_anchor import LicenseAnchor
from dr_saadat.apps.clinic.license_artifact import LicenseArtifactError
from dr_saadat.apps.clinic.license_host import check_host_license
from dr_saadat.apps.clinic.models import Installation


@pytest.mark.django_db
def test_snapshot_import_rejects_rollback_before_first_activation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installation = Installation.objects.create()
    key = Ed25519PrivateKey.generate()
    now = datetime(2026, 12, 9, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: now)
    state_key = b"r" * 32
    anchor_path = tmp_path / "state.json"
    LicenseAnchor(anchor_path, state_key).initialize(installation.installation_id)
    monkeypatch.setenv("DR_LICENSE_ANCHOR_PATH", str(anchor_path))
    monkeypatch.setenv("DR_LICENSE_STATE_KEY", base64.b64encode(state_key).decode())
    monkeypatch.setenv("DR_LICENSE_CLOCK_TOLERANCE_SECONDS", "0")
    monkeypatch.setenv("DR_LICENSE_REVOCATION_MAX_SECONDS", "86400")
    monkeypatch.setenv(
        "DR_LICENSE_PUBLIC_KEYS",
        json.dumps({"test": base64.b64encode(key.public_key().public_bytes_raw()).decode()}),
    )
    revoked = uuid4()
    initial = issue_snapshot(
        key,
        key_id="test",
        version=1,
        issued_at=now,
        valid_until=now + timedelta(hours=12),
        revoked_ids=[],
        maximum_lifetime=timedelta(days=1),
    )
    next_snapshot = issue_snapshot(
        key,
        key_id="test",
        version=2,
        issued_at=now,
        valid_until=now + timedelta(hours=12),
        revoked_ids=[revoked],
        maximum_lifetime=timedelta(days=1),
        previous_artifact=initial,
    )
    source = tmp_path / "vendor.json"
    source.write_bytes(initial)
    call_command("import_revocation_snapshot", file=source)
    source.write_bytes(next_snapshot)
    call_command("import_revocation_snapshot", file=source)
    installation.refresh_from_db()
    state = installation.license_state
    assert not installation.license_ever_activated
    assert state["record"]["revocation"]["version"] == 2

    source.write_bytes(initial)
    with pytest.raises(CommandError, match="Signed revocation import refused"):
        call_command("import_revocation_snapshot", file=source)
    installation.refresh_from_db()
    assert installation.license_state == state
    assert anchor_path.with_name("revocations.json").read_bytes() == next_snapshot
    with pytest.raises(LicenseArtifactError, match="^activation_required$"):
        check_host_license()

    source.write_bytes(b"invalid")
    with pytest.raises(CommandError, match="Signed revocation import refused"):
        call_command("import_revocation_snapshot", file=source)
    assert anchor_path.with_name("revocations.json").read_bytes() == next_snapshot
