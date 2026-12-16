"""Signed vendor revocation snapshots; verification and monotonic acceptance.

This module is deliberately independent of persistence. A production caller must
store the accepted version and digest in the authenticated Host state, and
must not grant access when a current signed snapshot is unavailable.
"""

import base64
import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from dr_saadat.apps.clinic.license_artifact import (
    MAX_OFFLINE_AUTHORIZATION,
    LicenseArtifactError,
    _identifier,
    _reject_constant,
    _timestamp,
    _unique_object,
    _uuid,
)

MAX_SNAPSHOT_BYTES = 1048576
_FIELDS = {
    "schema_version",
    "product",
    "action",
    "key_id",
    "version",
    "issued_at",
    "valid_until",
    "revoked_license_ids",
}


@dataclass(frozen=True)
class VerifiedRevocationSnapshot:
    version: int
    digest: str
    issued_at: datetime
    valid_until: datetime
    revoked_license_ids: frozenset[UUID]

    def require_unrevoked(self, license_id: UUID) -> None:
        if license_id in self.revoked_license_ids:
            raise LicenseArtifactError("license_revoked")


def verify_revocation_snapshot(
    artifact: bytes,
    *,
    public_keys: Mapping[str, bytes],
    effective_time: datetime,
    maximum_lifetime: timedelta,
    previous: VerifiedRevocationSnapshot | None = None,
    allow_expired_for_read_only: bool = False,
) -> VerifiedRevocationSnapshot:
    if effective_time.utcoffset() is None:
        raise LicenseArtifactError("invalid_effective_time")
    if (
        not isinstance(maximum_lifetime, timedelta)
        or not timedelta(0) < maximum_lifetime <= MAX_OFFLINE_AUTHORIZATION
    ):
        raise LicenseArtifactError("invalid_revocation_policy")
    if not isinstance(artifact, bytes) or not 0 < len(artifact) <= MAX_SNAPSHOT_BYTES:
        raise LicenseArtifactError("invalid_revocation_size")
    try:
        envelope = json.loads(
            artifact.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except LicenseArtifactError:
        raise
    except (ValueError, RecursionError, OverflowError) as exc:
        raise LicenseArtifactError("invalid_revocation_json") from exc
    if not isinstance(envelope, dict) or set(envelope) != {"algorithm", "payload", "signature"}:
        raise LicenseArtifactError("invalid_revocation_envelope")
    if envelope["algorithm"] != "Ed25519":
        raise LicenseArtifactError("unsupported_algorithm")
    payload = envelope["payload"]
    if not isinstance(payload, dict) or set(payload) != _FIELDS:
        raise LicenseArtifactError("invalid_revocation_claims")
    if type(payload["schema_version"]) is not int or payload["schema_version"] != 1:
        raise LicenseArtifactError("unsupported_schema")
    if payload["product"] != "dr-saadat" or payload["action"] != "license_revocation_snapshot":
        raise LicenseArtifactError("invalid_revocation_scope")
    version = payload["version"]
    if type(version) is not int or not 1 <= version <= 9223372036854775807:
        raise LicenseArtifactError("invalid_revocation_version")
    key = public_keys.get(_identifier(payload["key_id"]))
    if not isinstance(key, bytes) or len(key) != 32:
        raise LicenseArtifactError("unknown_or_invalid_key")
    issued = _timestamp(payload["issued_at"])
    until = _timestamp(payload["valid_until"])
    if not issued < until or until - issued > maximum_lifetime:
        raise LicenseArtifactError("invalid_revocation_window")
    if effective_time < issued or (effective_time >= until and not allow_expired_for_read_only):
        raise LicenseArtifactError("revocation_outside_validity")
    entries = payload["revoked_license_ids"]
    if not isinstance(entries, list) or len(entries) > 20000:
        raise LicenseArtifactError("invalid_revocation_entries")
    revoked = frozenset(_uuid(entry) for entry in entries)
    if len(revoked) != len(entries):
        raise LicenseArtifactError("duplicate_revocation_entry")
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
    digest = hashlib.sha256(canonical).hexdigest()
    if effective_time >= until and (previous is None or digest != previous.digest):
        raise LicenseArtifactError("revocation_outside_validity")
    if previous is not None:
        if version < previous.version or issued < previous.issued_at:
            raise LicenseArtifactError("stale_revocation_snapshot")
        if version == previous.version and digest != previous.digest:
            raise LicenseArtifactError("revocation_version_conflict")
        # A revoked license ID cannot be resurrected by a later snapshot.
        # A legitimate reinstatement uses a separately issued license ID.
        if not previous.revoked_license_ids.issubset(revoked):
            raise LicenseArtifactError("revocation_entries_removed")
    return VerifiedRevocationSnapshot(version, digest, issued, until, revoked)
