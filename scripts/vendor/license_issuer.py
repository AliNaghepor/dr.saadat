"""Vendor-only offline issuer. Never run on a clinic Host or package private keys.

Run from repository root: python -m scripts.vendor.license_issuer --help
Private keys must be encrypted PKCS#8 PEM files outside this checkout.
"""

from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
import re
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from dr_saadat.apps.clinic.license_artifact import (
    LicenseArtifactError,
    verify_license_artifact,
)

PRODUCT = "dr-saadat"
REPO_ROOT = Path(__file__).resolve().parents[2]


def _private_path(path: Path) -> Path:
    resolved = path.expanduser().resolve()
    if resolved.is_relative_to(REPO_ROOT):
        raise ValueError("Private key must be stored outside the repository.")
    return resolved


def _write_new(path: Path, content: bytes) -> None:
    # Exclusive creation prevents accidental replacement of a key or license.
    # Windows operators must also restrict the parent directory's NTFS ACL.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())


def _key_id(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", value):
        raise ValueError("Invalid key ID.")
    return value


def _utc(value: str) -> datetime:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value):
        raise ValueError("Time must use YYYY-MM-DDTHH:MM:SSZ.")
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def _format_utc(value: datetime) -> str:
    if value.utcoffset() is None:
        raise ValueError("UTC timestamp required.")
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def issue_artifact(
    key: Ed25519PrivateKey,
    *,
    key_id: str,
    installation_id: UUID,
    issued_at: datetime,
    not_before: datetime,
    expires_at: datetime,
    offline_valid_until: datetime,
    features: list[str],
    customer_reference: str | None = None,
) -> bytes:
    payload: dict[str, Any] = {
        "schema_version": 1,
        "product": PRODUCT,
        "license_id": str(uuid4()),
        "key_id": _key_id(key_id),
        "installation_id": str(installation_id),
        "issued_at": _format_utc(issued_at),
        "not_before": _format_utc(not_before),
        "expires_at": _format_utc(expires_at),
        "offline_valid_until": _format_utc(offline_valid_until),
        "features": sorted(features),
    }
    if customer_reference is not None:
        payload["customer_reference"] = customer_reference
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).encode("ascii")
    artifact = (
        json.dumps(
            {
                "algorithm": "Ed25519",
                "payload": payload,
                "signature": base64.b64encode(key.sign(canonical)).decode("ascii"),
            },
            ensure_ascii=True,
            indent=2,
        )
        + "\n"
    ).encode("utf-8")
    # Use the same verifier as the Host to reject malformed claims before export.
    verify_license_artifact(
        artifact,
        public_keys={key_id: key.public_key().public_bytes_raw()},
        expected_product=PRODUCT,
        expected_installation_id=installation_id,
        effective_time=_utc(payload["not_before"]),
    )
    return artifact


def _password(prompt: str) -> bytes:
    if not sys.stdin.isatty():
        raise ValueError("An interactive vendor terminal is required.")
    value = getpass.getpass(prompt)
    if not value:
        raise ValueError("A private-key passphrase is required.")
    return value.encode("utf-8")


def _generate(args: argparse.Namespace) -> None:
    path = _private_path(args.private_key)
    key_id = _key_id(args.key_id)
    password = _password("New private-key passphrase: ")
    if len(password) < 16:
        raise ValueError("Use a strong passphrase of at least 16 UTF-8 bytes.")
    if password != _password("Confirm passphrase: "):
        raise ValueError("Passphrases do not match.")
    key = Ed25519PrivateKey.generate()
    _write_new(
        path,
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.BestAvailableEncryption(password),
        ),
    )
    # Only public material is printed; copy this into protected Host configuration.
    print(json.dumps({key_id: base64.b64encode(key.public_key().public_bytes_raw()).decode()}))


def _issue(args: argparse.Namespace) -> None:
    from scripts.vendor.entitlement_ledger import register_license

    path = _private_path(args.private_key)
    ledger = _private_path(args.ledger)
    output = args.output.expanduser().resolve()
    if output in {path, ledger} or path == ledger or output.exists():
        raise ValueError("Distinct new output and protected ledger required.")
    key = serialization.load_pem_private_key(
        path.read_bytes(), password=_password("Private-key passphrase: ")
    )
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("An Ed25519 private key is required.")
    issued = datetime.now(UTC).replace(microsecond=0)
    artifact = issue_artifact(
        key,
        key_id=args.key_id,
        installation_id=UUID(args.installation_id),
        issued_at=issued,
        not_before=_utc(args.not_before),
        expires_at=_utc(args.expires_at),
        offline_valid_until=_utc(args.offline_valid_until),
        features=args.feature,
        customer_reference=args.customer_reference,
    )
    early_snapshot = None
    if args.early_retirement_revocations is not None:
        if args.mode != "transfer" or not args.review_reference:
            raise ValueError("Early retirement requires a reviewed transfer.")
        with args.early_retirement_revocations.open("rb") as stream:
            early_snapshot = stream.read(1048577)
    artifact = register_license(
        ledger,
        candidate=artifact,
        request_id=args.request_id,
        reference=args.customer_reference,
        mode=args.mode,
        installation_id=UUID(args.installation_id),
        public_keys={args.key_id: key.public_key().public_bytes_raw()},
        now=issued,
        previous_installation=args.previous_installation,
        review_reference=args.review_reference,
        early_retirement_snapshot=early_snapshot,
    )
    _write_new(output, artifact)
    print("Signed license artifact registered and exported.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("generate-key")
    generate.add_argument("--private-key", type=Path, required=True)
    generate.add_argument("--key-id", required=True)
    issue = commands.add_parser("issue")
    issue.add_argument("--private-key", type=Path, required=True)
    issue.add_argument("--key-id", required=True)
    issue.add_argument("--installation-id", required=True)
    issue.add_argument("--not-before", required=True)
    issue.add_argument("--expires-at", required=True)
    issue.add_argument("--offline-valid-until", required=True)
    issue.add_argument("--feature", action="append", required=True)
    issue.add_argument("--customer-reference", required=True)
    issue.add_argument("--ledger", required=True, type=Path)
    issue.add_argument("--request-id", required=True, type=UUID)
    issue.add_argument("--mode", required=True, choices=["purchase", "renew", "transfer"])
    issue.add_argument("--previous-installation", type=UUID)
    issue.add_argument("--review-reference")
    issue.add_argument("--early-retirement-revocations", type=Path)
    issue.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "generate-key":
            _generate(args)
        else:
            _issue(args)
    except LicenseArtifactError as exc:
        print(f"License claims rejected: {exc}", file=sys.stderr)
        return 1
    except OSError, ValueError, TypeError, sqlite3.Error:
        print(
            "Issuer operation failed. Check paths, passphrase and explicit claims.", file=sys.stderr
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
