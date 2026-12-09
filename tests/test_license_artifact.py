import base64
import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from dr_saadat.apps.clinic.license_artifact import (
    LicenseArtifactError,
    verify_license_artifact,
)

INSTALLATION = UUID("dd1ca338-a8d1-4ba7-9f1d-63156652456e")
NOW = datetime(2026, 12, 9, tzinfo=UTC)


def claims() -> dict:
    return {
        "schema_version": 1,
        "product": "dr-saadat",
        "license_id": str(uuid4()),
        "key_id": "test-key",
        "installation_id": str(INSTALLATION),
        "issued_at": "2026-12-01T00:00:00Z",
        "not_before": "2026-12-01T00:00:00Z",
        "expires_at": "2027-01-01T00:00:00Z",
        "offline_valid_until": "2026-12-20T00:00:00Z",
        "features": ["patients", "finance"],
    }


def envelope(payload: dict, key: Ed25519PrivateKey) -> dict:
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("ascii")
    return {
        "algorithm": "Ed25519",
        "payload": payload,
        "signature": base64.b64encode(key.sign(canonical)).decode("ascii"),
    }


def verify(raw: bytes, key: Ed25519PrivateKey, now: datetime = NOW):
    return verify_license_artifact(
        raw,
        public_keys={"test-key": key.public_key().public_bytes_raw()},
        expected_product="dr-saadat",
        expected_installation_id=INSTALLATION,
        effective_time=now,
    )


def encode(value: dict) -> bytes:
    return json.dumps(value).encode("utf-8")


def test_valid_signature_and_claims() -> None:
    key = Ed25519PrivateKey.generate()
    payload = claims()
    result = verify(encode(envelope(payload, key)), key)
    assert result.installation_id == INSTALLATION
    assert result.license_id == UUID(payload["license_id"])
    assert result.features == frozenset({"patients", "finance"})
    assert len(result.payload_digest) == 64


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("schema_version", True, "unsupported_schema"),
        ("schema_version", 2, "unsupported_schema"),
        ("key_id", "unknown", "unknown_or_invalid_key"),
        ("product", "another-product", "binding_mismatch"),
        ("installation_id", str(uuid4()), "binding_mismatch"),
        ("offline_valid_until", "2027-02-01T00:00:00Z", "invalid_time_window"),
        ("offline_valid_until", "2026-12-20T00:00:00+00:00", "invalid_timestamp"),
        ("features", ["patients", "patients"], "invalid_features"),
        ("features", [1], "invalid_claim"),
    ],
)
def test_invalid_signed_claims(field: str, value: object, reason: str) -> None:
    key = Ed25519PrivateKey.generate()
    payload = claims()
    payload[field] = value
    with pytest.raises(LicenseArtifactError, match=f"^{reason}$"):
        verify(encode(envelope(payload, key)), key)


@pytest.mark.parametrize(
    ("now", "reason"),
    [
        (datetime(2026, 11, 30, tzinfo=UTC), "not_yet_valid"),
        (datetime(2026, 12, 20, tzinfo=UTC), "offline_window_expired"),
        (datetime(2027, 1, 1, tzinfo=UTC), "expired"),
        (datetime(2026, 12, 9), "invalid_effective_time"),
    ],
)
def test_time_boundaries(now: datetime, reason: str) -> None:
    key = Ed25519PrivateKey.generate()
    with pytest.raises(LicenseArtifactError, match=f"^{reason}$"):
        verify(encode(envelope(claims(), key)), key, now)


def test_tampering_and_wrong_key() -> None:
    key = Ed25519PrivateKey.generate()
    artifact = envelope(claims(), key)
    with pytest.raises(LicenseArtifactError, match="^invalid_signature$"):
        verify(encode(artifact), Ed25519PrivateKey.generate())
    artifact["payload"]["features"] = ["patients"]
    with pytest.raises(LicenseArtifactError, match="^invalid_signature$"):
        verify(encode(artifact), key)


def test_duplicate_nested_json_key() -> None:
    key = Ed25519PrivateKey.generate()
    raw = encode(envelope(claims(), key)).replace(
        b'"schema_version": 1', b'"schema_version": 1, "schema_version": 1'
    )
    with pytest.raises(LicenseArtifactError, match="^duplicate_json_key$"):
        verify(raw, key)


def test_unsupported_algorithm_and_invalid_signature_encoding() -> None:
    key = Ed25519PrivateKey.generate()
    artifact = envelope(claims(), key)
    artifact["algorithm"] = "none"
    with pytest.raises(LicenseArtifactError, match="^unsupported_algorithm$"):
        verify(encode(artifact), key)
    artifact["algorithm"] = "Ed25519"
    artifact["signature"] = "!" * 88
    with pytest.raises(LicenseArtifactError, match="^invalid_signature_encoding$"):
        verify(encode(artifact), key)


def test_missing_verification_key_fails_closed() -> None:
    key = Ed25519PrivateKey.generate()
    with pytest.raises(LicenseArtifactError, match="^unknown_or_invalid_key$"):
        verify_license_artifact(
            encode(envelope(claims(), key)),
            public_keys={},
            expected_product="dr-saadat",
            expected_installation_id=INSTALLATION,
            effective_time=NOW,
        )
