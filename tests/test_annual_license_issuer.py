from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from scripts.vendor.annual_license_issuer import _export, annual_pair, registered_pair
from scripts.vendor.entitlement_ledger import register_license
from scripts.vendor.transfer_ledger import TransferLedgerError, initialize_ledger

from dr_saadat.apps.clinic.license_artifact import verify_license_artifact
from dr_saadat.apps.clinic.revocation_artifact import verify_revocation_snapshot


def test_annual_purchase_and_renewal_share_deadline_and_preserve_revocations(tmp_path):
    ledger = tmp_path / "vendor.sqlite3"
    initialize_ledger(ledger)
    key = Ed25519PrivateKey.generate()
    keys = {"test": key.public_key().public_bytes_raw()}
    host = uuid4()
    revoked = uuid4()
    start = datetime(2026, 12, 9, tzinfo=UTC)
    common = dict(key_id="test", installation_id=host, reference="sale-1", features=["patients"])
    first, first_snapshot = annual_pair(
        key,
        **common,
        now=start,
        previous=None,
        additional_revoked_ids=[revoked],
    )
    request = uuid4()
    kwargs = dict(reference="sale-1", installation_id=host, public_keys=keys)
    assert (
        register_license(
            ledger,
            **kwargs,
            candidate=first,
            request_id=request,
            mode="purchase",
            now=start,
            annual_snapshot=first_snapshot,
        )
        == first
    )
    assert registered_pair(ledger, request) == (first, first_snapshot)
    retry_time = start + timedelta(seconds=1)
    assert (
        register_license(
            ledger,
            **kwargs,
            candidate=first,
            request_id=request,
            mode="purchase",
            now=retry_time,
            annual_snapshot=first_snapshot,
        )
        == first
    )
    renewed_at = start + timedelta(days=365)
    renewed, snapshot = annual_pair(
        key,
        **common,
        now=renewed_at,
        previous=first_snapshot,
        additional_revoked_ids=[],
    )
    renewal_request = uuid4()
    assert (
        register_license(
            ledger,
            **kwargs,
            candidate=renewed,
            request_id=renewal_request,
            mode="renew",
            now=renewed_at,
            annual_snapshot=snapshot,
            annual_previous_snapshot=first_snapshot,
        )
        == renewed
    )
    checked = verify_license_artifact(
        renewed,
        public_keys=keys,
        expected_product="dr-saadat",
        expected_installation_id=host,
        effective_time=renewed_at,
    )
    verified = verify_revocation_snapshot(
        snapshot,
        public_keys=keys,
        effective_time=renewed_at,
        maximum_lifetime=timedelta(days=365),
    )
    assert checked.offline_valid_until == verified.valid_until == renewed_at + timedelta(days=365)
    assert verified.version == 2
    assert verified.revoked_license_ids == frozenset({revoked})
    assert registered_pair(ledger, renewal_request) == (renewed, snapshot)
    stale_time = renewed_at + timedelta(seconds=1)
    stale, stale_snapshot = annual_pair(
        key,
        **common,
        now=stale_time,
        previous=first_snapshot,
        additional_revoked_ids=[],
    )
    rejected = uuid4()
    with pytest.raises(TransferLedgerError, match="annual_predecessor_stale"):
        register_license(
            ledger,
            **kwargs,
            candidate=stale,
            request_id=rejected,
            mode="renew",
            now=stale_time,
            annual_snapshot=stale_snapshot,
            annual_previous_snapshot=first_snapshot,
        )
    assert registered_pair(ledger, rejected) is None


def test_annual_export_never_overwrites_different_artifact(tmp_path):
    output = tmp_path / "license.json"
    _export(output, b"registered")
    _export(output, b"registered")
    with pytest.raises(ValueError, match="different content"):
        _export(output, b"other")
    assert output.read_bytes() == b"registered"
