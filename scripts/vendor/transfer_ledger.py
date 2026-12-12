"""Vendor-side durable registry of signed restore approvals.

One protected ledger per vendor. No patient data, private signing key or
backup passphrase is stored. The registry prevents conflicting approvals
through the supported issuer; it does not prove offline source retirement
or constrain someone who independently controls the signing key.
"""

import argparse
import hashlib
import json
import os
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

from dr_saadat.apps.backup.restore_transfer import MAXIMUM_RESTORE_APPROVAL
from dr_saadat.apps.clinic.license_artifact import _timestamp, _uuid


class TransferLedgerError(ValueError):
    """Stable non-sensitive registry rejection."""


_SCHEMA = """
CREATE TABLE transfer_scope (
    source_installation TEXT PRIMARY KEY NOT NULL,
    source_license TEXT NOT NULL UNIQUE,
    destination_installation TEXT NOT NULL UNIQUE,
    destination_license TEXT NOT NULL UNIQUE,
    backup_sha256 TEXT NOT NULL,
    CHECK (source_installation <> destination_installation),
    CHECK (source_license <> destination_license)
);
CREATE TABLE transfer_approval (
    transfer_id TEXT PRIMARY KEY NOT NULL,
    source_installation TEXT NOT NULL REFERENCES transfer_scope(source_installation),
    issued_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    review_reference TEXT NOT NULL,
    artifact_sha256 TEXT NOT NULL UNIQUE,
    artifact BLOB NOT NULL
);
CREATE INDEX transfer_approval_source ON transfer_approval(source_installation, issued_at);
CREATE TABLE entitlement (
    reference TEXT PRIMARY KEY NOT NULL,
    current_installation TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);
CREATE TABLE entitlement_host (
    installation_id TEXT PRIMARY KEY NOT NULL,
    reference TEXT NOT NULL REFERENCES entitlement(reference),
    retired_at TEXT,
    retirement_review TEXT
);
CREATE TABLE issued_license (
    license_id TEXT PRIMARY KEY NOT NULL,
    request_id TEXT NOT NULL UNIQUE,
    reference TEXT NOT NULL REFERENCES entitlement(reference),
    installation_id TEXT NOT NULL REFERENCES entitlement_host(installation_id),
    mode TEXT NOT NULL CHECK(mode IN ('purchase','renew','transfer')),
    issued_at TEXT NOT NULL,
    offline_valid_until TEXT NOT NULL,
    artifact_sha256 TEXT NOT NULL UNIQUE,
    artifact BLOB NOT NULL,
    previous_installation TEXT,
    review_reference TEXT
);
CREATE INDEX issued_license_entitlement ON issued_license(reference, issued_at);
CREATE TABLE early_retirement (
    installation_id TEXT PRIMARY KEY NOT NULL REFERENCES entitlement_host(installation_id),
    request_id TEXT NOT NULL UNIQUE,
    review_reference TEXT NOT NULL,
    snapshot_sha256 TEXT NOT NULL,
    snapshot BLOB NOT NULL,
    recorded_at TEXT NOT NULL
);
PRAGMA user_version=3;
"""


def initialize_ledger(path: Path) -> None:
    """Explicit, exclusive initialization. Never recreate a lost ledger silently."""
    if not path.is_absolute():
        raise TransferLedgerError("ledger_path_must_be_absolute")
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA synchronous=FULL")
        db.executescript("BEGIN IMMEDIATE;\n" + _SCHEMA + "\nCOMMIT;")


def _connect(path: Path) -> sqlite3.Connection:
    if not path.is_absolute() or path.is_symlink() or not path.is_file():
        raise TransferLedgerError("ledger_unavailable")
    db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=15, isolation_level=None)
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        if db.execute("PRAGMA user_version").fetchone() != (3,):
            raise TransferLedgerError("ledger_schema_invalid")
        return db
    except BaseException:
        db.close()
        raise


def register_approval(
    path: Path,
    *,
    candidate: bytes,
    now: datetime,
    review_reference: str,
) -> bytes:
    """Persist before publication, or return the existing still-valid approval.

    Candidate must already be verified by the vendor issuer. Expiry never
    frees the transfer scope for a different destination or different backup.
    A renewed approval of exactly the same scope requires fresh review.
    """
    if not isinstance(review_reference, str) or not 1 <= len(review_reference.strip()) <= 128:
        raise TransferLedgerError("retirement_review_reference_required")
    if any(ord(char) < 32 for char in review_reference):
        raise TransferLedgerError("retirement_review_reference_invalid")
    if now.utcoffset() is None:
        raise TransferLedgerError("invalid_ledger_time")
    now = now.astimezone(UTC)
    try:
        if not isinstance(candidate, bytes) or not 0 < len(candidate) <= 16384:
            raise ValueError
        envelope = json.loads(candidate)
        payload = envelope["payload"]
        if payload["action"] != "license_transfer" or payload["product"] != "dr-saadat":
            raise ValueError
        source, old, destination, new, transfer_id = [
            str(_uuid(payload[field]))
            for field in (
                "source_installation_id",
                "source_license_id",
                "destination_installation_id",
                "destination_license_id",
                "transfer_id",
            )
        ]
        digest = payload["backup_sha256"]
        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or any(c not in "0123456789abcdef" for c in digest)
        ):
            raise ValueError
        issued = _timestamp(payload["issued_at"])
        expires = _timestamp(payload["expires_at"])
        if not issued <= now < expires or expires - issued > MAXIMUM_RESTORE_APPROVAL:
            raise ValueError
    except (ValueError, KeyError, TypeError, RecursionError) as exc:
        raise TransferLedgerError("invalid_verified_approval") from exc

    db = _connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        pair = db.execute(
            "SELECT s.reference, d.reference, d.mode, d.previous_installation, e.current_installation, "
            "h.retired_at, h.retirement_review "
            "FROM issued_license s JOIN issued_license d ON d.license_id=? "
            "JOIN entitlement e ON e.reference=d.reference "
            "JOIN entitlement_host h ON h.installation_id=s.installation_id "
            "WHERE s.license_id=? AND s.installation_id=? AND d.installation_id=?",
            (new, old, source, destination),
        ).fetchone()
        if (
            pair is None
            or pair[0] != pair[1]
            or pair[2] != "transfer"
            or pair[3] != source
            or pair[4] != destination
            or pair[5] is None
            or not pair[6]
        ):
            raise TransferLedgerError("transfer_not_registered_in_entitlement_history")
        row = db.execute(
            "SELECT source_license,destination_installation,destination_license,backup_sha256 "
            "FROM transfer_scope WHERE source_installation=?",
            (source,),
        ).fetchone()
        scope = (old, destination, new, digest)
        if row is not None and row != scope:
            raise TransferLedgerError("conflicting_transfer_scope")
        # A destination cannot itself have already been retired through this
        # registry. In particular A -> B -> A cannot resurrect A.
        if db.execute(
            "SELECT 1 FROM transfer_scope WHERE source_installation=?", (destination,)
        ).fetchone():
            raise TransferLedgerError("destination_already_transferred")
        if row is None:
            db.execute(
                "INSERT INTO transfer_scope VALUES (?,?,?,?,?)",
                (source, *scope),
            )
        previous = db.execute(
            "SELECT issued_at,expires_at,artifact_sha256,artifact,review_reference "
            "FROM transfer_approval WHERE source_installation=? ORDER BY issued_at DESC LIMIT 1",
            (source,),
        ).fetchone()
        if previous is not None:
            previous_issued, previous_expires, previous_hash, previous_artifact, previous_review = (
                previous
            )
            if hashlib.sha256(previous_artifact).hexdigest() != previous_hash:
                raise TransferLedgerError("ledger_artifact_corrupt")
            if now < _timestamp(previous_issued):
                raise TransferLedgerError("ledger_clock_rollback")
            if now < _timestamp(previous_expires):
                db.commit()
                return previous_artifact
            if issued <= _timestamp(previous_issued) or review_reference.strip() == previous_review:
                raise TransferLedgerError("new_retirement_review_required")
        db.execute(
            "INSERT INTO transfer_approval VALUES (?,?,?,?,?,?,?)",
            (
                transfer_id,
                source,
                payload["issued_at"],
                payload["expires_at"],
                review_reference.strip(),
                hashlib.sha256(candidate).hexdigest(),
                candidate,
            ),
        )
        db.commit()
        return candidate
    except sqlite3.IntegrityError as exc:
        raise TransferLedgerError("conflicting_transfer_scope") from exc
    except sqlite3.Error as exc:
        raise TransferLedgerError("ledger_write_failed") from exc
    finally:
        if db.in_transaction:
            db.rollback()
        db.close()


def main() -> int:
    from scripts.vendor.license_issuer import _private_path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--initialize", required=True, action="store_true")
    parser.add_argument("--ledger", required=True, type=Path)
    args = parser.parse_args()
    try:
        initialize_ledger(_private_path(args.ledger))
    except ValueError, OSError, sqlite3.Error:
        print(
            "Transfer ledger initialization refused; never replace an existing ledger.",
            file=sys.stderr,
        )
        return 1
    print("New transfer approval ledger initialized.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
