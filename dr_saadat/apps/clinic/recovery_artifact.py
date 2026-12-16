"""Strict verifier for a separately signed manager-password recovery artifact."""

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
    "installation_id",
    "nonce",
    "issued_at",
    "expires_at",
    "support_case",
    "user_id",
    "username",
}


@dataclass(frozen=True)
class VerifiedManagerRecovery:
    nonce: UUID
    installation_id: UUID
    user_id: int
    username: str
    support_case: str
    digest: str


def verify_manager_recovery(
    artifact: bytes,
    *,
    public_keys: Mapping[str, bytes],
    installation_id: UUID,
    effective_time: datetime,
    maximum_lifetime: timedelta,
) -> VerifiedManagerRecovery:
    """The trusted caller must supply the time and an explicitly approved lifetime."""
    if effective_time.utcoffset() is None:
        raise LicenseArtifactError("invalid_effective_time")
    if not isinstance(maximum_lifetime, timedelta) or maximum_lifetime <= timedelta(0):
        raise LicenseArtifactError("invalid_recovery_policy")
    if not isinstance(artifact, bytes) or not 0 < len(artifact) <= 16384:
        raise LicenseArtifactError("invalid_recovery_size")
    try:
        envelope = json.loads(
            artifact.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except LicenseArtifactError:
        raise
    except (ValueError, RecursionError, OverflowError) as exc:
        raise LicenseArtifactError("invalid_recovery_json") from exc
    if not isinstance(envelope, dict) or set(envelope) != {"algorithm", "payload", "signature"}:
        raise LicenseArtifactError("invalid_recovery_envelope")
    if envelope["algorithm"] != "Ed25519":
        raise LicenseArtifactError("unsupported_algorithm")
    payload = envelope["payload"]
    if not isinstance(payload, dict) or set(payload) != _FIELDS:
        raise LicenseArtifactError("invalid_recovery_claims")
    if type(payload["schema_version"]) is not int or payload["schema_version"] != 1:
        raise LicenseArtifactError("unsupported_schema")
    if payload["product"] != "dr-saadat" or payload["action"] != "manager_password_reset":
        raise LicenseArtifactError("invalid_recovery_scope")
    if _uuid(payload["installation_id"]) != installation_id:
        raise LicenseArtifactError("binding_mismatch")
    nonce = _uuid(payload["nonce"])
    case = _identifier(payload["support_case"])
    key_id = _identifier(payload["key_id"])
    key = public_keys.get(key_id)
    if not isinstance(key, bytes) or len(key) != 32:
        raise LicenseArtifactError("unknown_or_invalid_key")
    user_id = payload["user_id"]
    username = payload["username"]
    if type(user_id) is not int or not 0 < user_id <= 9223372036854775807:
        raise LicenseArtifactError("invalid_recovery_target")
    if not isinstance(username, str) or not 0 < len(username) <= 150:
        raise LicenseArtifactError("invalid_recovery_target")
    issued = _timestamp(payload["issued_at"])
    expires = _timestamp(payload["expires_at"])
    if not issued < expires or expires - issued > maximum_lifetime:
        raise LicenseArtifactError("invalid_recovery_window")
    if not issued <= effective_time < expires:
        raise LicenseArtifactError("recovery_outside_validity")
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
    return VerifiedManagerRecovery(
        nonce=nonce,
        installation_id=installation_id,
        user_id=user_id,
        username=username,
        support_case=case,
        digest=hashlib.sha256(canonical).hexdigest(),
    )
