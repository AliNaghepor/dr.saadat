"""Shared vendor entitlement history: register every issued license before export."""

import hashlib
import json
import sqlite3
from collections.abc import Mapping
from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID

from scripts.vendor.transfer_ledger import TransferLedgerError, _connect

from dr_saadat.apps.clinic.license_artifact import (
    _identifier,
    _timestamp,
    verify_license_artifact,
)
from dr_saadat.apps.clinic.revocation_artifact import verify_revocation_snapshot


def register_license(
    path: Path,
    *,
    candidate: bytes,
    request_id: UUID,
    reference: str,
    mode: str,
    installation_id: UUID,
    public_keys: Mapping[str, bytes],
    now: datetime,
    previous_installation: UUID | None = None,
    review_reference: str | None = None,
    early_retirement_snapshot: bytes | None = None,
    annual_snapshot: bytes | None = None,
    annual_previous_snapshot: bytes | None = None,
) -> bytes:
    """Atomic issuance, idempotent retry, one current Host per purchased entitlement.

    Early transfer is allowed only after explicit vendor review and a signed
    current snapshot revoking every still-valid source authorization.
    """
    if not isinstance(request_id, UUID) or request_id.int == 0:
        raise TransferLedgerError("invalid_issuance_request")
    reference = _identifier(reference)
    if mode not in {"purchase", "renew", "transfer"}:
        raise TransferLedgerError("invalid_issuance_mode")
    if mode == "transfer":
        if (
            previous_installation is None
            or previous_installation == installation_id
            or not isinstance(review_reference, str)
            or not 1 <= len(review_reference.strip()) <= 128
            or any(ord(char) < 32 for char in review_reference)
        ):
            raise TransferLedgerError("transfer_review_required")
        review_reference = review_reference.strip()
    elif (
        previous_installation is not None
        or review_reference is not None
        or early_retirement_snapshot is not None
    ):
        raise TransferLedgerError("unexpected_transfer_fields")
    verified = verify_license_artifact(
        candidate,
        public_keys=public_keys,
        expected_product="dr-saadat",
        expected_installation_id=installation_id,
        effective_time=now,
    )
    payload = json.loads(candidate)["payload"]
    annual = None
    if annual_snapshot is not None:
        if mode not in {"purchase", "renew"}:
            raise TransferLedgerError("annual_bundle_mode_invalid")
        annual = verify_revocation_snapshot(
            annual_snapshot,
            public_keys=public_keys,
            effective_time=now,
            maximum_lifetime=timedelta(days=365),
        )
        deadline = verified.issued_at + timedelta(days=365)
        if not (
            verified.not_before == verified.issued_at == annual.issued_at
            and verified.expires_at
            == verified.offline_valid_until
            == annual.valid_until
            == deadline
        ):
            raise TransferLedgerError("annual_bundle_window_mismatch")
        annual.require_unrevoked(verified.license_id)
    elif annual_previous_snapshot is not None:
        raise TransferLedgerError("unexpected_annual_predecessor")
    if payload.get("customer_reference") != reference:
        raise TransferLedgerError("entitlement_reference_mismatch")
    host = str(installation_id)
    previous = str(previous_installation) if previous_installation else None
    db = _connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS annual_license_bundle (
            request_id TEXT PRIMARY KEY NOT NULL REFERENCES issued_license(request_id),
            snapshot_version INTEGER NOT NULL UNIQUE,
            snapshot BLOB NOT NULL
        )""")
        stored = db.execute(
            "SELECT reference, installation_id, mode, previous_installation, review_reference, "
            "artifact_sha256, artifact FROM issued_license WHERE request_id=?",
            (str(request_id),),
        ).fetchone()
        current = db.execute(
            "SELECT current_installation FROM entitlement WHERE reference=?",
            (reference,),
        ).fetchone()
        if stored is not None:
            registered_snapshot = db.execute(
                "SELECT snapshot FROM annual_license_bundle WHERE request_id=?",
                (str(request_id),),
            ).fetchone()
            if registered_snapshot != ((annual_snapshot,) if annual_snapshot is not None else None):
                raise TransferLedgerError("issuance_request_conflict")
            if stored[:5] != (reference, host, mode, previous, review_reference) or current != (
                host,
            ):
                raise TransferLedgerError("issuance_request_conflict")
            evidence = db.execute(
                "SELECT snapshot_sha256 FROM early_retirement WHERE request_id=?",
                (str(request_id),),
            ).fetchone()
            expected_evidence = (
                (hashlib.sha256(early_retirement_snapshot).hexdigest(),)
                if early_retirement_snapshot is not None
                else None
            )
            if evidence != expected_evidence:
                raise TransferLedgerError("issuance_request_conflict")
            old = stored[6]
            if hashlib.sha256(old).hexdigest() != stored[5]:
                raise TransferLedgerError("ledger_artifact_corrupt")
            verify_license_artifact(
                old,
                public_keys=public_keys,
                expected_product="dr-saadat",
                expected_installation_id=installation_id,
                effective_time=now,
            )
            old_payload = json.loads(old)["payload"]
            fields = set(payload) | set(old_payload)
            if any(
                payload.get(k) != old_payload.get(k) for k in fields - {"license_id", "issued_at"}
            ):
                raise TransferLedgerError("issuance_request_conflict")
            db.commit()
            return old
        if annual is not None:
            previous_snapshot = None
            if annual_previous_snapshot is not None:
                previous_payload = json.loads(annual_previous_snapshot)["payload"]
                previous_snapshot = verify_revocation_snapshot(
                    annual_previous_snapshot,
                    public_keys=public_keys,
                    effective_time=_timestamp(previous_payload["issued_at"]),
                    maximum_lifetime=timedelta(days=365),
                )
            latest_snapshot = db.execute(
                "SELECT snapshot FROM annual_license_bundle ORDER BY snapshot_version DESC LIMIT 1"
            ).fetchone()
            if latest_snapshot is not None:
                stored_payload = json.loads(latest_snapshot[0])["payload"]
                last = verify_revocation_snapshot(
                    latest_snapshot[0],
                    public_keys=public_keys,
                    effective_time=_timestamp(stored_payload["issued_at"]),
                    maximum_lifetime=timedelta(days=365),
                )
                if previous_snapshot is None or previous_snapshot.version < last.version:
                    raise TransferLedgerError("annual_predecessor_stale")
                verify_revocation_snapshot(
                    annual_previous_snapshot,
                    public_keys=public_keys,
                    effective_time=previous_snapshot.issued_at,
                    maximum_lifetime=timedelta(days=365),
                    previous=last,
                )
            if annual.version != (previous_snapshot.version + 1 if previous_snapshot else 1):
                raise TransferLedgerError("annual_snapshot_version_invalid")
            verify_revocation_snapshot(
                annual_snapshot,
                public_keys=public_keys,
                effective_time=now,
                maximum_lifetime=timedelta(days=365),
                previous=previous_snapshot,
            )
        timestamp = payload["issued_at"]
        if mode == "purchase":
            if current is not None:
                raise TransferLedgerError("entitlement_already_exists")
            db.execute("INSERT INTO entitlement VALUES (?,?,?)", (reference, host, timestamp))
            db.execute("INSERT INTO entitlement_host VALUES (?,?,NULL,NULL)", (host, reference))
        else:
            if current is None:
                raise TransferLedgerError("entitlement_not_found")
            latest = db.execute(
                "SELECT MAX(issued_at) FROM issued_license WHERE reference=?",
                (reference,),
            ).fetchone()[0]
            if latest is None or _timestamp(timestamp) <= _timestamp(latest):
                raise TransferLedgerError("issuance_clock_not_monotonic")
            if mode == "renew":
                if current != (host,):
                    raise TransferLedgerError("host_not_current")
            else:
                if current != (previous,):
                    raise TransferLedgerError("transfer_source_not_current")
                outstanding = db.execute(
                    "SELECT MAX(offline_valid_until) FROM issued_license WHERE installation_id=?",
                    (previous,),
                ).fetchone()[0]
                if outstanding is None:
                    raise TransferLedgerError("source_issuance_history_missing")
                if now < _timestamp(outstanding) and early_retirement_snapshot is None:
                    raise TransferLedgerError("source_offline_authorization_still_valid")
                if early_retirement_snapshot is not None:
                    snapshot = verify_revocation_snapshot(
                        early_retirement_snapshot,
                        public_keys=public_keys,
                        effective_time=now,
                        maximum_lifetime=timedelta(days=365),
                    )
                    outstanding_ids = {
                        UUID(row[0])
                        for row in db.execute(
                            "SELECT license_id FROM issued_license "
                            "WHERE installation_id=? AND offline_valid_until>?",
                            (previous, timestamp),
                        )
                    }
                    if not outstanding_ids.issubset(snapshot.revoked_license_ids):
                        raise TransferLedgerError("outstanding_source_licenses_not_revoked")
                    snapshot.require_unrevoked(verified.license_id)
                    db.execute(
                        "INSERT INTO early_retirement VALUES (?,?,?,?,?,?)",
                        (
                            previous,
                            str(request_id),
                            review_reference,
                            hashlib.sha256(early_retirement_snapshot).hexdigest(),
                            early_retirement_snapshot,
                            timestamp,
                        ),
                    )
                db.execute(
                    "UPDATE entitlement_host SET retired_at=?,retirement_review=? WHERE installation_id=?",
                    (timestamp, review_reference, previous),
                )
                db.execute("INSERT INTO entitlement_host VALUES (?,?,NULL,NULL)", (host, reference))
                db.execute(
                    "UPDATE entitlement SET current_installation=? WHERE reference=?",
                    (host, reference),
                )
        db.execute(
            "INSERT INTO issued_license VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                str(verified.license_id),
                str(request_id),
                reference,
                host,
                mode,
                timestamp,
                payload["offline_valid_until"],
                hashlib.sha256(candidate).hexdigest(),
                candidate,
                previous,
                review_reference,
            ),
        )
        if annual is not None:
            db.execute(
                "INSERT INTO annual_license_bundle VALUES (?,?,?)",
                (str(request_id), annual.version, annual_snapshot),
            )
        db.commit()
        return candidate
    except sqlite3.IntegrityError as exc:
        raise TransferLedgerError("conflicting_entitlement_or_host") from exc
    except sqlite3.Error as exc:
        raise TransferLedgerError("ledger_write_failed") from exc
    finally:
        if db.in_transaction:
            db.rollback()
        db.close()
