"""Verification of vendor-signed device-transfer authorizations.

Verification alone does not retire the source or activate the destination.
The redemption coordinator must enforce one-time consumption at both ends,
and obtain evidence that the source can no longer use the old license.
"""

import base64
import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from dr_saadat.apps.clinic.license_artifact import (
    LicenseArtifactError,
    _identifier,
    _reject_constant,
    _timestamp,
    _unique_object,
    _uuid,
)

_FIELDS = {
    "schema_version",
    "product",
    "action",
    "key_id",
    "transfer_id",
    "source_installation_id",
    "source_license_id",
    "destination_installation_id",
    "destination_license_id",
    "issued_at",
    "expires_at",
}


@dataclass(frozen=True)
class VerifiedTransfer:
    transfer_id: UUID
    source_installation_id: UUID
    source_license_id: UUID
    destination_installation_id: UUID
    destination_license_id: UUID
    digest: str
    backup_sha256: str | None = None


def verify_transfer(
    artifact: bytes,
    *,
    public_keys: Mapping[str, bytes],
    source_installation_id: UUID,
    source_license_id: UUID,
    destination_installation_id: UUID,
    destination_license_id: UUID,
    effective_time: datetime,
    maximum_lifetime: timedelta,
    expected_backup_sha256: str | None = None,
) -> VerifiedTransfer:
    if effective_time.utcoffset() is None:
        raise LicenseArtifactError("invalid_effective_time")
    if not isinstance(maximum_lifetime, timedelta) or maximum_lifetime <= timedelta(0):
        raise LicenseArtifactError("invalid_transfer_policy")
    if not isinstance(artifact, bytes) or not 0 < len(artifact) <= 16384:
        raise LicenseArtifactError("invalid_transfer_size")
    try:
        envelope = json.loads(
            artifact.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except LicenseArtifactError:
        raise
    except (ValueError, RecursionError, OverflowError) as exc:
        raise LicenseArtifactError("invalid_transfer_json") from exc
    if not isinstance(envelope, dict) or set(envelope) != {"algorithm", "payload", "signature"}:
        raise LicenseArtifactError("invalid_transfer_envelope")
    if envelope["algorithm"] != "Ed25519":
        raise LicenseArtifactError("unsupported_algorithm")
    payload = envelope["payload"]
    # Ordinary device transfers and backup-bound restore authorizations have
    # distinct exact schemas. An ordinary transfer cannot authorize a restore.
    required = _FIELDS if expected_backup_sha256 is None else _FIELDS | {"backup_sha256"}
    if not isinstance(payload, dict) or set(payload) != required:
        raise LicenseArtifactError("invalid_transfer_claims")
    if expected_backup_sha256 is not None and (
        not isinstance(expected_backup_sha256, str)
        or not re.fullmatch(r"[0-9a-f]{64}", expected_backup_sha256)
        or payload["backup_sha256"] != expected_backup_sha256
    ):
        raise LicenseArtifactError("transfer_backup_binding_mismatch")
    if type(payload["schema_version"]) is not int or payload["schema_version"] != 1:
        raise LicenseArtifactError("unsupported_schema")
    if payload["product"] != "dr-saadat" or payload["action"] != "license_transfer":
        raise LicenseArtifactError("invalid_transfer_scope")
    transfer_id = _uuid(payload["transfer_id"])
    if (
        _uuid(payload["source_installation_id"]) != source_installation_id
        or _uuid(payload["source_license_id"]) != source_license_id
        or _uuid(payload["destination_installation_id"]) != destination_installation_id
        or _uuid(payload["destination_license_id"]) != destination_license_id
        or source_installation_id == destination_installation_id
        or source_license_id == destination_license_id
    ):
        raise LicenseArtifactError("transfer_binding_mismatch")
    issued = _timestamp(payload["issued_at"])
    expires = _timestamp(payload["expires_at"])
    if not issued < expires or expires - issued > maximum_lifetime:
        raise LicenseArtifactError("invalid_transfer_window")
    if not issued <= effective_time < expires:
        raise LicenseArtifactError("transfer_outside_validity")
    key = public_keys.get(_identifier(payload["key_id"]))
    if not isinstance(key, bytes) or len(key) != 32:
        raise LicenseArtifactError("unknown_or_invalid_key")
    signature = envelope["signature"]
    if not isinstance(signature, str) or len(signature) != 88:
        raise LicenseArtifactError("invalid_signature_encoding")
    try:
        decoded = base64.b64decode(signature, validate=True)
        if len(decoded) != 64 or base64.b64encode(decoded).decode("ascii") != signature:
            raise ValueError
    except ValueError as exc:
        raise LicenseArtifactError("invalid_signature_encoding") from exc
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).encode("ascii")
    try:
        Ed25519PublicKey.from_public_bytes(key).verify(decoded, canonical)
    except (InvalidSignature, ValueError) as exc:
        raise LicenseArtifactError("invalid_signature") from exc
    return VerifiedTransfer(
        transfer_id,
        source_installation_id,
        source_license_id,
        destination_installation_id,
        destination_license_id,
        hashlib.sha256(canonical).hexdigest(),
        expected_backup_sha256,
    )
