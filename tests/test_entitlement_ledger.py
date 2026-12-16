from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from scripts.vendor.entitlement_ledger import register_license
from scripts.vendor.license_issuer import issue_artifact
from scripts.vendor.revocation_issuer import issue_snapshot
from scripts.vendor.transfer_ledger import TransferLedgerError, initialize_ledger

NOW = datetime(2026, 12, 9, tzinfo=UTC)


def test_purchase_renew_transfer_and_retry_share_one_entitlement(tmp_path: Path) -> None:
    ledger = tmp_path / "vendor.sqlite3"
    initialize_ledger(ledger)
    key = Ed25519PrivateKey.generate()
    keys = {"test": key.public_key().public_bytes_raw()}
    source, target = uuid4(), uuid4()
    reference = "sale-001"

    def issue(
        host: UUID,
        mode: str,
        now: datetime,
        request: UUID | None = None,
        previous: UUID | None = None,
        ref: str = reference,
    ) -> bytes:
        artifact = issue_artifact(
            key,
            key_id="test",
            installation_id=host,
            issued_at=now,
            not_before=now,
            expires_at=now + timedelta(days=1),
            offline_valid_until=now + timedelta(days=1),
            features=["all"],
            customer_reference=ref,
        )
        return register_license(
            ledger,
            candidate=artifact,
            request_id=request or uuid4(),
            reference=ref,
            mode=mode,
            installation_id=host,
            public_keys=keys,
            now=now,
            previous_installation=previous,
            review_reference="retire-001" if previous else None,
        )

    request = uuid4()
    first = issue(source, "purchase", NOW, request)
    assert issue(source, "purchase", NOW, request) == first
    with pytest.raises(TransferLedgerError, match="entitlement_already_exists"):
        issue(target, "purchase", NOW)
    with pytest.raises(TransferLedgerError, match="conflicting_entitlement_or_host"):
        issue(source, "purchase", NOW, ref="sale-002")

    renewal = NOW + timedelta(hours=12)
    issue(source, "renew", renewal)
    with pytest.raises(TransferLedgerError, match="host_not_current"):
        issue(target, "renew", renewal + timedelta(seconds=1))
    with pytest.raises(TransferLedgerError, match="source_offline_authorization_still_valid"):
        issue(target, "transfer", NOW + timedelta(days=1), previous=source)

    transferred = NOW + timedelta(days=2)
    issue(target, "transfer", transferred, previous=source)
    with pytest.raises(TransferLedgerError, match="host_not_current"):
        issue(source, "renew", transferred + timedelta(seconds=1))
    issue(target, "renew", transferred + timedelta(hours=1))


def test_unregistered_entitlement_cannot_be_renewed(tmp_path: Path) -> None:
    ledger = tmp_path / "vendor.sqlite3"
    initialize_ledger(ledger)
    key = Ed25519PrivateKey.generate()
    host = uuid4()
    artifact = issue_artifact(
        key,
        key_id="test",
        installation_id=host,
        issued_at=NOW,
        not_before=NOW,
        expires_at=NOW + timedelta(days=1),
        offline_valid_until=NOW + timedelta(days=1),
        features=["all"],
        customer_reference="unknown",
    )
    with pytest.raises(TransferLedgerError, match="entitlement_not_found"):
        register_license(
            ledger,
            candidate=artifact,
            request_id=uuid4(),
            reference="unknown",
            mode="renew",
            installation_id=host,
            public_keys={"test": key.public_key().public_bytes_raw()},
            now=NOW,
        )


def test_vendor_approved_early_transfer_requires_revoking_all_live_source_licenses(
    tmp_path: Path,
) -> None:
    ledger = tmp_path / "vendor.sqlite3"
    initialize_ledger(ledger)
    key = Ed25519PrivateKey.generate()
    keys = {"test": key.public_key().public_bytes_raw()}
    source, target = uuid4(), uuid4()
    from dr_saadat.apps.clinic.license_artifact import verify_license_artifact

    def candidate(host: UUID, now: datetime) -> bytes:
        return issue_artifact(
            key,
            key_id="test",
            installation_id=host,
            issued_at=now,
            not_before=now,
            expires_at=now + timedelta(days=365),
            offline_valid_until=now + timedelta(days=365),
            features=["all"],
            customer_reference="sale-early",
        )

    issued = []
    for mode, now in (("purchase", NOW), ("renew", NOW + timedelta(days=1))):
        artifact = candidate(source, now)
        register_license(
            ledger,
            candidate=artifact,
            request_id=uuid4(),
            reference="sale-early",
            mode=mode,
            installation_id=source,
            public_keys=keys,
            now=now,
        )
        issued.append(
            verify_license_artifact(
                artifact,
                public_keys=keys,
                expected_product="dr-saadat",
                expected_installation_id=source,
                effective_time=now,
            ).license_id
        )

    now = NOW + timedelta(days=2)
    new = candidate(target, now)
    request = uuid4()

    def transfer(snapshot: bytes | None) -> bytes:
        return register_license(
            ledger,
            candidate=new,
            request_id=request,
            reference="sale-early",
            mode="transfer",
            installation_id=target,
            public_keys=keys,
            now=now,
            previous_installation=source,
            review_reference="hardware-failure-001",
            early_retirement_snapshot=snapshot,
        )

    def snapshot(ids: list[UUID]) -> bytes:
        return issue_snapshot(
            key,
            key_id="test",
            version=1,
            issued_at=now,
            valid_until=now + timedelta(days=365),
            revoked_ids=ids,
            maximum_lifetime=timedelta(days=365),
        )

    with pytest.raises(TransferLedgerError, match="source_offline_authorization_still_valid"):
        transfer(None)
    with pytest.raises(TransferLedgerError, match="outstanding_source_licenses_not_revoked"):
        transfer(snapshot(issued[:1]))
    complete = snapshot(issued)
    assert transfer(complete) == new
    assert transfer(complete) == new
    with pytest.raises(TransferLedgerError, match="issuance_request_conflict"):
        transfer(None)
