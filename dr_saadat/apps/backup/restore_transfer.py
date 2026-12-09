"""Backup-bound vendor transfer preflight; never activates or replaces a live Host."""

import base64
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from dr_saadat.apps.clinic.license_artifact import (
    LicenseArtifactError,
    verify_license_artifact,
)
from dr_saadat.apps.clinic.revocation_artifact import verify_revocation_snapshot
from dr_saadat.apps.clinic.transfer_artifact import VerifiedTransfer, verify_transfer

# A narrowly scoped restore approval must be fresh. This is separate from the
# 365-day commercial authorization and from the backup recovery passphrase.
MAXIMUM_RESTORE_APPROVAL = timedelta(hours=24)


@dataclass(frozen=True)
class RestoreTransferInputs:
    authorization: bytes
    destination_license: bytes
    revocations: bytes
    public_keys: Mapping[str, bytes]
    destination_id: UUID
    effective_time: datetime
    revocation_maximum_lifetime: timedelta


def verify_restored_transfer(
    *,
    inputs: RestoreTransferInputs,
    source_id: UUID,
    source_state: Any,
    backup_sha256: str,
) -> VerifiedTransfer:
    """Verify signatures against the authenticated, restored archive.

    The old Host MAC key is intentionally not imported. The backup AEAD binds
    the restored state, and the original license's signature is checked again.
    This is not proof of source retirement: the vendor must review outstanding
    authorizations before signing a transfer.
    """
    try:
        if not isinstance(source_state, dict):
            raise ValueError
        record = source_state["record"]
        old_artifact = base64.b64decode(record["artifact"], validate=True)
        old_id = UUID(record["license_id"])
        old_digest = record["digest"]
        if record["seen"].get(str(old_id)) != old_digest:
            raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise LicenseArtifactError("restore_source_license_state_invalid") from exc

    source = verify_license_artifact(
        old_artifact,
        public_keys=inputs.public_keys,
        expected_product="dr-saadat",
        expected_installation_id=source_id,
        effective_time=inputs.effective_time,
        allow_expired_for_read_only=True,
    )
    if source.license_id != old_id or source.payload_digest != old_digest:
        raise LicenseArtifactError("restore_source_license_state_invalid")

    destination = verify_license_artifact(
        inputs.destination_license,
        public_keys=inputs.public_keys,
        expected_product="dr-saadat",
        expected_installation_id=inputs.destination_id,
        effective_time=inputs.effective_time,
    )
    transfer = verify_transfer(
        inputs.authorization,
        public_keys=inputs.public_keys,
        source_installation_id=source_id,
        source_license_id=source.license_id,
        destination_installation_id=inputs.destination_id,
        destination_license_id=destination.license_id,
        effective_time=inputs.effective_time,
        maximum_lifetime=MAXIMUM_RESTORE_APPROVAL,
        expected_backup_sha256=backup_sha256,
    )
    snapshot = verify_revocation_snapshot(
        inputs.revocations,
        public_keys=inputs.public_keys,
        effective_time=inputs.effective_time,
        maximum_lifetime=inputs.revocation_maximum_lifetime,
    )
    if source.license_id not in snapshot.revoked_license_ids:
        raise LicenseArtifactError("restore_source_not_revoked")
    snapshot.require_unrevoked(destination.license_id)
    return transfer
