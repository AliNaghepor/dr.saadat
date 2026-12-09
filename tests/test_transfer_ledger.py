"""Exercise the actual SQLite approval ledger, without production keys."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from scripts.vendor.transfer_ledger import (
    TransferLedgerError,
    initialize_ledger,
    register_approval,
)

NOW = datetime(2026, 12, 9, tzinfo=UTC)


def _candidate(
    *, source: str, old: str, destination: str, new: str,
    issued: datetime = NOW, digest: str = "a" * 64,
) -> bytes:
    # The issuer verifies signatures before calling the ledger. These
    # synthetic candidates isolate the registry's transactional behavior.
    return json.dumps({"payload": {
        "product": "dr-saadat", "action": "license_transfer",
        "transfer_id": str(uuid4()), "source_installation_id": source,
        "source_license_id": old, "destination_installation_id": destination,
        "destination_license_id": new, "backup_sha256": digest,
        "issued_at": issued.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "expires_at": (issued + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }}).encode()


@pytest.fixture
def ledger(tmp_path: Path) -> Path:
    path = tmp_path / "vendor.sqlite3"
    initialize_ledger(path)
    return path


def test_ledger_requires_explicit_initialization_and_refuses_overwrite(
    tmp_path: Path, ledger: Path,
) -> None:
    with pytest.raises(FileExistsError):
        initialize_ledger(ledger)
    missing = tmp_path / "missing.sqlite3"
    candidate = _candidate(
        source=str(uuid4()), old=str(uuid4()), destination=str(uuid4()), new=str(uuid4()),
    )
    with pytest.raises(TransferLedgerError, match="ledger_unavailable"):
        register_approval(missing, candidate=candidate, now=NOW, review_reference="case-1")
    assert not missing.exists()


def test_same_scope_reuses_original_and_expiry_never_changes_destination(ledger: Path) -> None:
    scope = dict(source=str(uuid4()), old=str(uuid4()), destination=str(uuid4()), new=str(uuid4()))
    first = _candidate(**scope)
    assert register_approval(ledger, candidate=first, now=NOW, review_reference="case-1") == first
    assert register_approval(
        ledger, candidate=_candidate(**scope), now=NOW, review_reference="case-1",
    ) == first
    with pytest.raises(TransferLedgerError, match="conflicting_transfer_scope"):
        register_approval(
            ledger, candidate=_candidate(**scope, digest="b" * 64), now=NOW,
            review_reference="case-2",
        )
    later = NOW + timedelta(hours=2)
    with pytest.raises(TransferLedgerError, match="conflicting_transfer_scope"):
        register_approval(
            ledger,
            candidate=_candidate(**{**scope, "destination": str(uuid4()), "new": str(uuid4())}, issued=later),
            now=later, review_reference="case-2",
        )
    refreshed = _candidate(**scope, issued=later)
    with pytest.raises(TransferLedgerError, match="new_retirement_review_required"):
        register_approval(ledger, candidate=refreshed, now=later, review_reference="case-1")
    assert register_approval(
        ledger, candidate=refreshed, now=later, review_reference="case-2",
    ) == refreshed


def test_concurrent_conflicting_approvals_only_one_wins(ledger: Path) -> None:
    source, old = str(uuid4()), str(uuid4())
    candidates = [
        _candidate(source=source, old=old, destination=str(uuid4()), new=str(uuid4()))
        for _ in range(2)
    ]

    def attempt(candidate: bytes) -> str:
        try:
            register_approval(ledger, candidate=candidate, now=NOW, review_reference="case-1")
            return "accepted"
        except TransferLedgerError as exc:
            return str(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, candidates))
    assert sorted(results) == ["accepted", "conflicting_transfer_scope"]


def test_retired_destination_cannot_be_reused(ledger: Path) -> None:
    a, b, old, new = (str(uuid4()) for _ in range(4))
    register_approval(
        ledger, candidate=_candidate(source=a, old=old, destination=b, new=new),
        now=NOW, review_reference="case-1",
    )
    with pytest.raises(TransferLedgerError, match="destination_already_transferred"):
        register_approval(
            ledger, candidate=_candidate(source=b, old=new, destination=a, new=str(uuid4())),
            now=NOW, review_reference="case-2",
        )
