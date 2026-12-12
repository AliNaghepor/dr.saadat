"""Vendor-only issuance of backup-bound restore approval.

The operator must review the authoritative issuance history and source
retirement independently. A revocation file is NOT proof an offline Host
has received it. This command does not create or activate a new license.
"""

import argparse
import base64
import json
import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from scripts.vendor.license_issuer import _format_utc, _key_id, _password, _private_path, _write_new
from scripts.vendor.transfer_ledger import register_approval

from dr_saadat.apps.backup.restore_transfer import (
    MAXIMUM_RESTORE_APPROVAL,
    RestoreTransferInputs,
    verify_restored_transfer,
)
from dr_saadat.apps.clinic.license_artifact import verify_license_artifact
from dr_saadat.apps.clinic.transfer_artifact import verify_transfer


def issue_restore_approval(
    key: Ed25519PrivateKey,
    *,
    key_id: str,
    source_id: UUID,
    source_artifact: bytes,
    destination_id: UUID,
    destination_artifact: bytes,
    revocations: bytes,
    backup_sha256: str,
    now: datetime,
    lifetime: timedelta,
    revocation_maximum_lifetime: timedelta,
) -> bytes:
    if not timedelta(0) < lifetime <= MAXIMUM_RESTORE_APPROVAL:
        raise ValueError("Invalid restore approval lifetime.")
    keys = {_key_id(key_id): key.public_key().public_bytes_raw()}
    old = verify_license_artifact(
        source_artifact,
        public_keys=keys,
        expected_product="dr-saadat",
        expected_installation_id=source_id,
        effective_time=now,
        allow_expired_for_read_only=True,
    )
    new = verify_license_artifact(
        destination_artifact,
        public_keys=keys,
        expected_product="dr-saadat",
        expected_installation_id=destination_id,
        effective_time=now,
    )
    payload = {
        "schema_version": 1,
        "product": "dr-saadat",
        "action": "license_transfer",
        "key_id": key_id,
        "transfer_id": str(uuid4()),
        "source_installation_id": str(source_id),
        "source_license_id": str(old.license_id),
        "destination_installation_id": str(destination_id),
        "destination_license_id": str(new.license_id),
        "backup_sha256": backup_sha256,
        "issued_at": _format_utc(now),
        "expires_at": _format_utc(now + lifetime),
    }
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("ascii")
    artifact = json.dumps(
        {
            "algorithm": "Ed25519",
            "payload": payload,
            "signature": base64.b64encode(key.sign(canonical)).decode("ascii"),
        }
    ).encode("utf-8")
    verify_restored_transfer(
        inputs=RestoreTransferInputs(
            artifact,
            destination_artifact,
            revocations,
            keys,
            destination_id,
            now,
            revocation_maximum_lifetime,
        ),
        source_id=source_id,
        source_state={
            "record": {
                "artifact": base64.b64encode(source_artifact).decode("ascii"),
                "license_id": str(old.license_id),
                "digest": old.payload_digest,
                "seen": {str(old.license_id): old.payload_digest},
            }
        },
        backup_sha256=backup_sha256,
    )
    return artifact


def _read_bounded(path: Path, maximum: int) -> bytes:
    with path.open("rb") as stream:
        return stream.read(maximum + 1)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-key", required=True, type=Path)
    parser.add_argument("--key-id", required=True)
    parser.add_argument("--source-id", required=True, type=UUID)
    parser.add_argument("--source-license", required=True, type=Path)
    parser.add_argument("--destination-id", required=True, type=UUID)
    parser.add_argument("--destination-license", required=True, type=Path)
    parser.add_argument("--revocations", required=True, type=Path)
    parser.add_argument("--backup-sha256", required=True)
    parser.add_argument("--lifetime-seconds", required=True, type=int)
    parser.add_argument("--revocation-maximum-seconds", required=True, type=int)
    parser.add_argument("--confirm-retirement-reviewed", action="store_true", required=True)
    parser.add_argument("--ledger", required=True, type=Path)
    parser.add_argument("--review-reference", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        private = _private_path(args.private_key)
        ledger = _private_path(args.ledger)
        output = args.output.resolve()
        if output in {private, ledger} or private == ledger or output.exists():
            raise ValueError("Distinct new output and protected ledger required.")
        key = serialization.load_pem_private_key(
            private.read_bytes(), password=_password("Vendor private-key passphrase: ")
        )
        if not isinstance(key, Ed25519PrivateKey):
            raise ValueError("Ed25519 key required.")
        now = datetime.now(UTC).replace(microsecond=0)
        artifact = issue_restore_approval(
            key,
            key_id=args.key_id,
            source_id=args.source_id,
            source_artifact=_read_bounded(args.source_license, 65536),
            destination_id=args.destination_id,
            destination_artifact=_read_bounded(args.destination_license, 65536),
            revocations=_read_bounded(args.revocations, 1048576),
            backup_sha256=args.backup_sha256,
            now=now,
            lifetime=timedelta(seconds=args.lifetime_seconds),
            revocation_maximum_lifetime=timedelta(seconds=args.revocation_maximum_seconds),
        )
        candidate = json.loads(artifact)["payload"]
        artifact = register_approval(
            ledger,
            candidate=artifact,
            now=now,
            review_reference=args.review_reference,
        )
        # An idempotently retrieved approval must still verify under current
        # vendor trust and the exact requested source/destination/archive.
        verify_transfer(
            artifact,
            public_keys={args.key_id: key.public_key().public_bytes_raw()},
            source_installation_id=args.source_id,
            source_license_id=UUID(candidate["source_license_id"]),
            destination_installation_id=args.destination_id,
            destination_license_id=UUID(candidate["destination_license_id"]),
            effective_time=now,
            maximum_lifetime=MAXIMUM_RESTORE_APPROVAL,
            expected_backup_sha256=args.backup_sha256,
        )
        _write_new(output, artifact)
    except ValueError, TypeError, OSError, OverflowError, sqlite3.Error:
        print("Restore approval issuance refused.", file=sys.stderr)
        return 1
    print("Signed backup-bound restore approval created; no Host activated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
