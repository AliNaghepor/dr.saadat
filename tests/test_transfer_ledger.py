"""Exercise the actual SQLite approval ledger, without production keys."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from scripts.vendor.entitlement_ledger import register_license
from scripts.vendor.license_issuer import issue_artifact
from scripts.vendor.transfer_ledger import (
    TransferLedgerError,
    initialize_ledger,
    register_approval,
)

NOW = datetime(2026, 12, 9, tzinfo=UTC)


def _candidate(
    *,
    source: str,
    old: str,
    destination: str,
    new: str,
    issued: datetime = NOW,
    digest: str = "a" * 64,
) -> bytes:
    # The issuer verifies signatures before calling the ledger. These
    # synthetic candidates isolate the registry's transactional behavior.
    return json.dumps(
        {
            "payload": {
                "product": "dr-saadat",
                "action": "license_transfer",
                "transfer_id": str(uuid4()),
                "source_installation_id": source,
                "source_license_id": old,
                "destination_installation_id": destination,
                "destination_license_id": new,
                "backup_sha256": digest,
                "issued_at": issued.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "expires_at": (issued + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        }
    ).encode()


@pytest.fixture
def ledger(tmp_path: Path) -> Path:
    path = tmp_path / "vendor.sqlite3"
    initialize_ledger(path)
    return path


def test_ledger_requires_explicit_initialization_and_refuses_overwrite(
    tmp_path: Path,
    ledger: Path,
) -> None:
    with pytest.raises(FileExistsError):
        initialize_ledger(ledger)
    missing = tmp_path / "missing.sqlite3"
    candidate = _candidate(
        source=str(uuid4()),
        old=str(uuid4()),
        destination=str(uuid4()),
        new=str(uuid4()),
    )
    with pytest.raises(TransferLedgerError, match="ledger_unavailable"):
        register_approval(missing, candidate=candidate, now=NOW, review_reference="case-1")
    assert not missing.exists()


def _registered_pair(ledger: Path) -> dict[str, str]:
    key = Ed25519PrivateKey.generate()
    keys = {"test": key.public_key().public_bytes_raw()}
    source, destination = uuid4(), uuid4()
    reference = "sale-" + uuid4().hex

    def issue(host: UUID, now: datetime, mode: str) -> str:
        artifact = issue_artifact(
            key,
            key_id="test",
            installation_id=host,
            issued_at=now,
            not_before=now,
            expires_at=now + timedelta(days=1),
            offline_valid_until=now + timedelta(days=1),
            features=["all"],
            customer_reference=reference,
        )
        register_license(
            ledger,
            candidate=artifact,
            request_id=uuid4(),
            reference=reference,
            mode=mode,
            installation_id=host,
            public_keys=keys,
            now=now,
            previous_installation=source if mode == "transfer" else None,
            review_reference="retirement-1" if mode == "transfer" else None,
        )
        return json.loads(artifact)["payload"]["license_id"]

    old = issue(source, NOW - timedelta(days=2), "purchase")
    new = issue(destination, NOW, "transfer")
    return dict(source=str(source), old=old, destination=str(destination), new=new)


def test_same_scope_reuses_original_and_expiry_never_changes_destination(ledger: Path) -> None:
    scope = _registered_pair(ledger)
    first = _candidate(**scope)
    assert register_approval(ledger, candidate=first, now=NOW, review_reference="case-1") == first
    assert (
        register_approval(
            ledger,
            candidate=_candidate(**scope),
            now=NOW,
            review_reference="case-1",
        )
        == first
    )
    with pytest.raises(TransferLedgerError, match="conflicting_transfer_scope"):
        register_approval(
            ledger,
            candidate=_candidate(**scope, digest="b" * 64),
            now=NOW,
            review_reference="case-2",
        )
    later = NOW + timedelta(hours=2)
    with pytest.raises(TransferLedgerError, match="transfer_not_registered_in_entitlement_history"):
        register_approval(
            ledger,
            candidate=_candidate(
                **{**scope, "destination": str(uuid4()), "new": str(uuid4())}, issued=later
            ),
            now=later,
            review_reference="case-2",
        )
    refreshed = _candidate(**scope, issued=later)
    with pytest.raises(TransferLedgerError, match="new_retirement_review_required"):
        register_approval(ledger, candidate=refreshed, now=later, review_reference="case-1")
    assert (
        register_approval(
            ledger,
            candidate=refreshed,
            now=later,
            review_reference="case-2",
        )
        == refreshed
    )


def test_concurrent_conflicting_approvals_only_one_wins(ledger: Path) -> None:
    scope = _registered_pair(ledger)
    candidates = [_candidate(**scope, digest=d) for d in ("a" * 64, "b" * 64)]

    def attempt(candidate: bytes) -> str:
        try:
            register_approval(ledger, candidate=candidate, now=NOW, review_reference="case-1")
            return "accepted"
        except TransferLedgerError as exc:
            return str(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, candidates))
    assert sorted(results) == ["accepted", "conflicting_transfer_scope"]


def test_unregistered_transfer_is_refused(ledger: Path) -> None:
    with pytest.raises(TransferLedgerError, match="transfer_not_registered_in_entitlement_history"):
        register_approval(
            ledger,
            candidate=_candidate(
                source=str(uuid4()), old=str(uuid4()), destination=str(uuid4()), new=str(uuid4())
            ),
            now=NOW,
            review_reference="case-1",
        )
