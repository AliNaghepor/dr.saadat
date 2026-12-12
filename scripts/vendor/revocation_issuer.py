"""Vendor-only signed revocation snapshot issuance; never shipped to a Host."""

import argparse
import base64
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from scripts.vendor.license_issuer import (
    _format_utc,
    _key_id,
    _password,
    _private_path,
    _utc,
    _write_new,
)

from dr_saadat.apps.clinic.license_artifact import LicenseArtifactError
from dr_saadat.apps.clinic.revocation_artifact import verify_revocation_snapshot


def issue_snapshot(
    key: Ed25519PrivateKey,
    *,
    key_id: str,
    version: int,
    issued_at: datetime,
    valid_until: datetime,
    revoked_ids: list[UUID],
    maximum_lifetime: timedelta,
    previous_artifact: bytes | None = None,
) -> bytes:
    public_keys = {key_id: key.public_key().public_bytes_raw()}
    previous = None
    if previous_artifact is not None:
        # Verify the historical signature at its original issue time, rather
        # than treating an expired snapshot as current authorization.
        previous_payload = json.loads(previous_artifact)["payload"]
        previous = verify_revocation_snapshot(
            previous_artifact,
            public_keys=public_keys,
            effective_time=_utc(previous_payload["issued_at"]),
            maximum_lifetime=maximum_lifetime,
        )
        if version <= previous.version:
            raise LicenseArtifactError("stale_revocation_snapshot")
    elif version != 1:
        raise LicenseArtifactError("previous_revocation_snapshot_required")

    payload = {
        "schema_version": 1,
        "product": "dr-saadat",
        "action": "license_revocation_snapshot",
        "key_id": _key_id(key_id),
        "version": version,
        "issued_at": _format_utc(issued_at),
        "valid_until": _format_utc(valid_until),
        "revoked_license_ids": sorted(str(item) for item in revoked_ids),
    }
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("ascii")
    artifact = json.dumps(
        {
            "algorithm": "Ed25519",
            "payload": payload,
            "signature": base64.b64encode(key.sign(canonical)).decode("ascii"),
        },
        ensure_ascii=True,
        indent=2,
    ).encode("utf-8")
    verify_revocation_snapshot(
        artifact,
        public_keys=public_keys,
        effective_time=_utc(payload["issued_at"]),
        maximum_lifetime=maximum_lifetime,
        previous=previous,
    )
    return artifact


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-key", required=True, type=Path)
    parser.add_argument("--key-id", required=True)
    parser.add_argument("--version", required=True, type=int)
    parser.add_argument("--valid-until", required=True)
    parser.add_argument("--maximum-lifetime-seconds", required=True, type=int)
    parser.add_argument("--revoked-license-id", action="append", default=[])
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        private_path = _private_path(args.private_key)
        if args.output.resolve() == private_path:
            raise ValueError("Output cannot replace private key.")
        if not 1 <= args.maximum_lifetime_seconds <= 31536000:
            raise ValueError("Explicit positive lifetime required.")
        key = serialization.load_pem_private_key(
            private_path.read_bytes(), password=_password("Vendor key passphrase: ")
        )
        if not isinstance(key, Ed25519PrivateKey):
            raise ValueError("Ed25519 key required.")
        previous = args.previous.read_bytes() if args.previous else None
        artifact = issue_snapshot(
            key,
            key_id=args.key_id,
            version=args.version,
            issued_at=datetime.now(UTC).replace(microsecond=0),
            valid_until=_utc(args.valid_until),
            revoked_ids=[UUID(item) for item in args.revoked_license_id],
            maximum_lifetime=timedelta(seconds=args.maximum_lifetime_seconds),
            previous_artifact=previous,
        )
        _write_new(args.output, artifact)
    except ValueError, TypeError, KeyError, OSError, OverflowError:
        print(
            "Snapshot issuance refused. Check explicit policy, version, previous snapshot and key.",
            file=sys.stderr,
        )
        return 1
    print("Signed revocation snapshot created.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
