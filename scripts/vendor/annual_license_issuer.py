"""Vendor-only annual issuance; use one authoritative protected ledger.

Run python -m scripts.vendor.annual_license_issuer --help on the vendor machine.
The latest signed revocation snapshot must be supplied for each new request.
Never distribute the ledger or private key. Only the two signed JSON artifacts
are exported. A retry of a registered request re-exports its exact artifacts.
"""

import argparse
import hashlib
import json
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from scripts.vendor.entitlement_ledger import register_license
from scripts.vendor.license_issuer import _password, _private_path, _write_new, issue_artifact
from scripts.vendor.revocation_issuer import issue_snapshot
from scripts.vendor.transfer_ledger import TransferLedgerError, _connect

from dr_saadat.apps.clinic.license_artifact import (
    MAX_OFFLINE_AUTHORIZATION,
    _timestamp,
    verify_license_artifact,
)
from dr_saadat.apps.clinic.revocation_artifact import (
    MAX_SNAPSHOT_BYTES,
    verify_revocation_snapshot,
)


def annual_pair(
    key: Ed25519PrivateKey,
    *,
    key_id: str,
    installation_id: UUID,
    reference: str,
    features: list[str],
    now: datetime,
    previous: bytes | None,
    additional_revoked_ids: list[UUID],
) -> tuple[bytes, bytes]:
    if now.utcoffset() is None:
        raise ValueError("UTC time required.")
    issued = now.astimezone(UTC).replace(microsecond=0)
    deadline = issued + MAX_OFFLINE_AUTHORIZATION
    revoked = set(additional_revoked_ids)
    version = 1
    if previous is not None:
        payload = json.loads(previous)["payload"]
        verified = verify_revocation_snapshot(
            previous,
            public_keys={key_id: key.public_key().public_bytes_raw()},
            effective_time=_timestamp(payload["issued_at"]),
            maximum_lifetime=MAX_OFFLINE_AUTHORIZATION,
        )
        revoked.update(verified.revoked_license_ids)
        version = verified.version + 1
    snapshot = issue_snapshot(
        key,
        key_id=key_id,
        version=version,
        issued_at=issued,
        valid_until=deadline,
        revoked_ids=list(revoked),
        maximum_lifetime=MAX_OFFLINE_AUTHORIZATION,
        previous_artifact=previous,
    )
    artifact = issue_artifact(
        key,
        key_id=key_id,
        installation_id=installation_id,
        issued_at=issued,
        not_before=issued,
        expires_at=deadline,
        offline_valid_until=deadline,
        features=features,
        customer_reference=reference,
    )
    return artifact, snapshot


def registered_pair(ledger: Path, request_id: UUID) -> tuple[bytes, bytes] | None:
    db = _connect(ledger)
    try:
        # Existing v3 ledgers gain this additive table on first annual issuance.
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='annual_license_bundle'"
        ).fetchone():
            return None
        row = db.execute(
            "SELECT l.artifact,l.artifact_sha256,b.snapshot FROM issued_license l "
            "JOIN annual_license_bundle b ON b.request_id=l.request_id WHERE l.request_id=?",
            (str(request_id),),
        ).fetchone()
        if row is None:
            return None
        if hashlib.sha256(row[0]).hexdigest() != row[1]:
            raise TransferLedgerError("ledger_artifact_corrupt")
        return row[0], row[2]
    finally:
        db.close()


def _export(path: Path, content: bytes) -> None:
    if path.exists():
        if not path.is_file() or path.is_symlink() or path.read_bytes() != content:
            raise ValueError("Output already exists with different content.")
        return
    _write_new(path, content)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-key", type=Path, required=True)
    parser.add_argument("--key-id", required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--request-id", type=UUID, required=True)
    parser.add_argument("--installation-id", type=UUID, required=True)
    parser.add_argument("--customer-reference", required=True)
    parser.add_argument("--mode", choices=["purchase", "renew"], required=True)
    parser.add_argument("--feature", action="append", required=True)
    prior = parser.add_mutually_exclusive_group(required=True)
    prior.add_argument("--previous", type=Path)
    prior.add_argument("--first-snapshot", action="store_true")
    parser.add_argument("--revoked-license-id", type=UUID, action="append", default=[])
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        key_path, ledger = _private_path(args.private_key), _private_path(args.ledger)
        output = args.output_dir.resolve()
        if key_path == ledger or output in {key_path.parent, ledger.parent}:
            raise ValueError("Use a separate artifact export directory.")
        output_paths = (output / "license.json", output / "revocations.json")
        if any(path.resolve() in {key_path, ledger} for path in output_paths):
            raise ValueError("Protected file cannot be an output.")
        key = serialization.load_pem_private_key(
            key_path.read_bytes(),
            password=_password("Vendor private-key passphrase: "),
        )
        if not isinstance(key, Ed25519PrivateKey):
            raise ValueError("An Ed25519 private key is required.")
        now = datetime.now(UTC).replace(microsecond=0)
        public_keys = {args.key_id: key.public_key().public_bytes_raw()}
        previous = None
        existing = registered_pair(ledger, args.request_id)
        if existing is None:
            if args.previous:
                with args.previous.open("rb") as stream:
                    previous = stream.read(MAX_SNAPSHOT_BYTES + 1)
            artifact, snapshot = annual_pair(
                key,
                key_id=args.key_id,
                installation_id=args.installation_id,
                reference=args.customer_reference,
                features=args.feature,
                now=now,
                previous=previous,
                additional_revoked_ids=args.revoked_license_id,
            )
        else:
            artifact, snapshot = existing
            verified = verify_license_artifact(
                artifact,
                public_keys=public_keys,
                expected_product="dr-saadat",
                expected_installation_id=args.installation_id,
                effective_time=now,
            )
            if verified.features != frozenset(args.feature):
                raise TransferLedgerError("issuance_request_conflict")
            if args.revoked_license_id:
                registered_snapshot = verify_revocation_snapshot(
                    snapshot,
                    public_keys=public_keys,
                    effective_time=now,
                    maximum_lifetime=MAX_OFFLINE_AUTHORIZATION,
                )
                if not set(args.revoked_license_id).issubset(
                    registered_snapshot.revoked_license_ids
                ):
                    raise TransferLedgerError("issuance_request_conflict")
        # Reject conflicting pre-existing output before changing the ledger.
        for path, content in zip(output_paths, (artifact, snapshot), strict=True):
            if path.exists() and (
                path.is_symlink() or not path.is_file() or path.read_bytes() != content
            ):
                raise ValueError("Output already exists with different content.")
        artifact = register_license(
            ledger,
            candidate=artifact,
            request_id=args.request_id,
            reference=args.customer_reference,
            mode=args.mode,
            installation_id=args.installation_id,
            public_keys=public_keys,
            now=now,
            annual_snapshot=snapshot,
            annual_previous_snapshot=previous,
        )
        output.mkdir(parents=False, exist_ok=True)
        _export(output_paths[0], artifact)
        _export(output_paths[1], snapshot)
    except OSError, ValueError, TypeError, KeyError, sqlite3.Error:
        print(
            "Annual issuance refused. Check ledger, request, latest snapshot, key and export path.",
            file=sys.stderr,
        )
        return 1
    print(
        "Registered annual license and revocations exported. Import the snapshot on Host before activating the license."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
