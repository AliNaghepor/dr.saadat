import base64
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from django.utils import timezone
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from dr_saadat.apps.clinic.license_artifact import (
    LicenseArtifactError,
    VerifiedLicense,
    verify_license_artifact,
)

from dr_saadat.apps.clinic.license_state import accept_or_check_license
from dr_saadat.apps.clinic.models import Installation

INSTALLATION = UUID("dd1ca338-a8d1-4ba7-9f1d-63156652456e")
NOW = datetime(2026, 12, 9, tzinfo=UTC)


def claims() -> dict[str, object]:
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


def envelope(payload: dict[str, object], key: Ed25519PrivateKey) -> dict:
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("ascii")
    return {
        "algorithm": "Ed25519",
        "payload": payload,
        "signature": base64.b64encode(key.sign(canonical)).decode("ascii"),
    }


def verify(raw: bytes, key: Ed25519PrivateKey, now: datetime = NOW) -> VerifiedLicense:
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
    assert result.license_id == UUID(str(payload["license_id"]))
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


@pytest.mark.django_db
def test_durable_license_state_and_clock_rollback(monkeypatch: pytest.MonkeyPatch) -> None:
    installation = Installation.objects.create(installation_id=INSTALLATION)
    key = Ed25519PrivateKey.generate()
    def check(artifact: bytes | None = None) -> VerifiedLicense:
        return accept_or_check_license(
            public_keys={"test-key": key.public_key().public_bytes_raw()},
            state_key=b"t" * 32,
            expected_product="dr-saadat",
            clock_tolerance=timedelta(seconds=2),
            artifact=artifact,
        )

    monkeypatch.setattr(timezone, "now", lambda: NOW)
    with pytest.raises(LicenseArtifactError, match="^activation_required$"):
        check()
    first = encode(envelope(claims(), key))
    accepted = check(first)
    assert check(first) == accepted
    assert check() == accepted
    monkeypatch.setattr(timezone, "now", lambda: NOW + timedelta(days=1))
    assert check() == accepted
    monkeypatch.setattr(timezone, "now", lambda: NOW)
    with pytest.raises(LicenseArtifactError, match="^clock_rollback$"):
        check()
    installation.refresh_from_db()
    assert installation.license_ever_activated
    installation.license_state = None
    installation.save(update_fields=["license_state"])
    with pytest.raises(LicenseArtifactError, match="^missing_or_corrupt_state$"):
        check(first)


@pytest.mark.django_db
def test_renewal_replay_and_expired_clock_observation(monkeypatch: pytest.MonkeyPatch) -> None:
    Installation.objects.create(installation_id=INSTALLATION)
    key = Ed25519PrivateKey.generate()

    def check(artifact: bytes | None = None) -> VerifiedLicense:
        return accept_or_check_license(
            public_keys={"test-key": key.public_key().public_bytes_raw()},
            state_key=b"t" * 32,
            expected_product="dr-saadat",
            clock_tolerance=timedelta(0),
            artifact=artifact,
        )

    monkeypatch.setattr(timezone, "now", lambda: NOW)
    first = claims()
    first_raw = encode(envelope(first, key))
    check(first_raw)
    conflict = {**first, "features": ["patients"]}
    with pytest.raises(LicenseArtifactError, match="^license_id_conflict$"):
        check(encode(envelope(conflict, key)))
    second = {
        **claims(),
        "issued_at": "2026-12-05T00:00:00Z",
        "not_before": "2026-12-05T00:00:00Z",
    }
    renewed = check(encode(envelope(second, key)))
    with pytest.raises(LicenseArtifactError, match="^stale_renewal$"):
        check(first_raw)
    assert check() == renewed
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 20, tzinfo=UTC))
    with pytest.raises(LicenseArtifactError, match="^offline_window_expired$"):
        check()
    monkeypatch.setattr(timezone, "now", lambda: NOW)
    with pytest.raises(LicenseArtifactError, match="^clock_rollback$"):
        check()


def test_approved_offline_window_is_exactly_365_days() -> None:
    key = Ed25519PrivateKey.generate()
    issued = datetime(2026, 12, 9, tzinfo=UTC)
    deadline = issued + timedelta(days=365)
    payload = {
        **claims(),
        "issued_at": issued.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "not_before": issued.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "expires_at": "2036-12-09T00:00:00Z",
        "offline_valid_until": deadline.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    artifact = encode(envelope(payload, key))
    assert verify(artifact, key, deadline - timedelta(seconds=1)).offline_valid_until == deadline
    with pytest.raises(LicenseArtifactError, match="^offline_window_expired$"):
        verify(artifact, key, deadline)
    too_long = {
        **payload,
        "offline_valid_until": (deadline + timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    with pytest.raises(LicenseArtifactError, match="^offline_window_too_long$"):
        verify(encode(envelope(too_long, key)), key, issued)
