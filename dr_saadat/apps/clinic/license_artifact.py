"""Strict v1 signed license artifact verification; no issuance or persistence.

Wire format: UTF-8 JSON envelope with algorithm, payload, and signature.
The Ed25519 signature covers the payload serialized as sorted-key compact
ASCII JSON. Signature encoding is standard padded Base64. Timestamps use
UTC YYYY-MM-DDTHH:MM:SSZ. This module does not grant API access: callers
must separately enforce durable time, renewal, revocation and recovery.
"""

import base64
import binascii
import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

_REQUIRED = {
    "schema_version",
    "product",
    "license_id",
    "key_id",
    "installation_id",
    "issued_at",
    "not_before",
    "expires_at",
    "offline_valid_until",
    "features",
}
_OPTIONAL = {"customer_reference"}
_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
_TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
MAX_ARTIFACT_BYTES = 65536
MAX_OFFLINE_AUTHORIZATION = timedelta(days=365)


class LicenseArtifactError(ValueError):
    """Stable safe reason code; never includes artifact or secret contents."""


@dataclass(frozen=True)
class VerifiedLicense:
    license_id: UUID
    installation_id: UUID
    key_id: str
    product: str
    issued_at: datetime
    not_before: datetime
    expires_at: datetime
    offline_valid_until: datetime
    features: frozenset[str]
    payload_digest: str
    # Runtime observations are not part of the signed payload or its equality.
    access_valid_until: datetime | None = field(default=None, compare=False)
    observed_at: datetime | None = field(default=None, compare=False)
    revocation_valid_until: datetime | None = field(default=None, compare=False)
    read_only: bool = field(default=False, compare=False)


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise LicenseArtifactError("duplicate_json_key")
        result[key] = value
    return result


def _reject_constant(value: str) -> Any:
    raise LicenseArtifactError("invalid_json")


def _identifier(value: Any) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise LicenseArtifactError("invalid_claim")
    return value


def _uuid(value: Any) -> UUID:
    if not isinstance(value, str):
        raise LicenseArtifactError("invalid_claim")
    try:
        parsed = UUID(value)
    except ValueError as exc:
        raise LicenseArtifactError("invalid_claim") from exc
    if str(parsed) != value or parsed.int == 0:
        raise LicenseArtifactError("invalid_claim")
    return parsed


def _timestamp(value: Any) -> datetime:
    if not isinstance(value, str) or not _TIMESTAMP.fullmatch(value):
        raise LicenseArtifactError("invalid_timestamp")
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError as exc:
        raise LicenseArtifactError("invalid_timestamp") from exc


def verify_license_artifact(
    artifact: bytes,
    *,
    public_keys: Mapping[str, bytes],
    expected_product: str,
    expected_installation_id: UUID,
    effective_time: datetime,
    allow_expired_for_read_only: bool = False,
) -> VerifiedLicense:
    """Verify signature, binding and signed time window, using caller-supplied time.

    effective_time must come from the server's trusted clock/high-water policy,
    not a renderer or client. No commercial policy defaults are applied.
    """
    if effective_time.tzinfo is None or effective_time.utcoffset() is None:
        raise LicenseArtifactError("invalid_effective_time")
    if not isinstance(artifact, bytes) or len(artifact) > MAX_ARTIFACT_BYTES:
        raise LicenseArtifactError("invalid_artifact_size")
    try:
        envelope = json.loads(
            artifact.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except (UnicodeError, json.JSONDecodeError, RecursionError, OverflowError) as exc:
        raise LicenseArtifactError("invalid_json") from exc
    except LicenseArtifactError:
        raise
    except ValueError as exc:
        raise LicenseArtifactError("invalid_json") from exc
    if not isinstance(envelope, dict) or set(envelope) != {"algorithm", "payload", "signature"}:
        raise LicenseArtifactError("invalid_envelope")
    if envelope["algorithm"] != "Ed25519":
        raise LicenseArtifactError("unsupported_algorithm")
    payload = envelope["payload"]
    if not isinstance(payload, dict) or not _REQUIRED <= set(payload) <= (_REQUIRED | _OPTIONAL):
        raise LicenseArtifactError("invalid_claims")
    if type(payload["schema_version"]) is not int or payload["schema_version"] != 1:
        raise LicenseArtifactError("unsupported_schema")
    key_id = _identifier(payload["key_id"])
    key = public_keys.get(key_id)
    if not isinstance(key, bytes) or len(key) != 32:
        raise LicenseArtifactError("unknown_or_invalid_key")
    product = _identifier(payload["product"])
    license_id = _uuid(payload["license_id"])
    installation_id = _uuid(payload["installation_id"])
    issued = _timestamp(payload["issued_at"])
    not_before = _timestamp(payload["not_before"])
    expires = _timestamp(payload["expires_at"])
    offline_until = _timestamp(payload["offline_valid_until"])
    features = payload["features"]
    if not isinstance(features, list) or len(features) > 256:
        raise LicenseArtifactError("invalid_features")
    feature_set = frozenset(_identifier(feature) for feature in features)
    if len(feature_set) != len(features):
        raise LicenseArtifactError("invalid_features")
    if "customer_reference" in payload:
        ref = payload["customer_reference"]
        if not isinstance(ref, str) or len(ref) > 256:
            raise LicenseArtifactError("invalid_claim")
    signature_text = envelope["signature"]
    if not isinstance(signature_text, str) or len(signature_text) != 88:
        raise LicenseArtifactError("invalid_signature_encoding")
    try:
        signature = base64.b64decode(signature_text, validate=True)
        if len(signature) != 64 or base64.b64encode(signature).decode("ascii") != signature_text:
            raise LicenseArtifactError("invalid_signature_encoding")
    except (binascii.Error, ValueError) as exc:
        raise LicenseArtifactError("invalid_signature_encoding") from exc
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).encode("ascii")
    try:
        Ed25519PublicKey.from_public_bytes(key).verify(signature, canonical)
    except (InvalidSignature, ValueError) as exc:
        raise LicenseArtifactError("invalid_signature") from exc
    if product != expected_product or installation_id != expected_installation_id:
        raise LicenseArtifactError("binding_mismatch")
    if not issued <= not_before < offline_until <= expires:
        raise LicenseArtifactError("invalid_time_window")
    if offline_until - issued > MAX_OFFLINE_AUTHORIZATION:
        raise LicenseArtifactError("offline_window_too_long")
    if effective_time < not_before:
        raise LicenseArtifactError("not_yet_valid")
    if not allow_expired_for_read_only and effective_time >= expires:
        raise LicenseArtifactError("expired")
    if not allow_expired_for_read_only and effective_time >= offline_until:
        raise LicenseArtifactError("offline_window_expired")
    return VerifiedLicense(
        license_id=license_id,
        installation_id=installation_id,
        key_id=key_id,
        product=product,
        issued_at=issued,
        not_before=not_before,
        expires_at=expires,
        offline_valid_until=offline_until,
        features=feature_set,
        payload_digest=hashlib.sha256(canonical).hexdigest(),
    )
