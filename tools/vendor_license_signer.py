"""Vendor-only signer for offline license and support documents.

This script is not part of the Django package. Private keys must live outside this
repository and outside every customer installation.
"""

from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
import re
import stat
import sys
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

DOMAINS = {
    "license": "DR-SAADAT-OFFLINE-LICENSE-V1",
    "control": "DR-SAADAT-LICENSE-CONTROL-V1",
    "support": "DR-SAADAT-SUPPORT-RESPONSE-V1",
}
KEY_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
MAX_PAYLOAD_BYTES = 1024 * 1024


def canonical_message(domain: str, key_id: str, payload: dict[str, Any]) -> bytes:
    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return domain.encode("ascii") + b"\n" + key_id.encode("ascii") + b"\n" + canonical


def load_private_key(path_value: str) -> Ed25519PrivateKey:
    key_path = Path(path_value).expanduser().resolve()
    repository_root = Path(__file__).resolve().parents[1]
    if key_path == repository_root or repository_root in key_path.parents:
        raise ValueError("Private signing keys must be stored outside the repository.")
    if not key_path.is_file() or key_path.stat().st_size > 64 * 1024:
        raise ValueError("Private key file is missing or has an invalid size.")
    if os.name != "nt" and stat.S_IMODE(key_path.stat().st_mode) & 0o077:
        raise ValueError("Private key file permissions must be restricted to its owner.")
    key_data = key_path.read_bytes()
    password = None
    if b"ENCRYPTED" in key_data:
        password = getpass.getpass("Vendor private-key passphrase: ").encode("utf-8")
    try:
        private_key = serialization.load_pem_private_key(key_data, password=password)
    except (TypeError, ValueError) as exc:
        raise ValueError("Private key could not be loaded.") from exc
    if not isinstance(private_key, Ed25519PrivateKey):
        raise ValueError("Only Ed25519 private keys are supported.")
    return private_key


def main() -> int:
    parser = argparse.ArgumentParser(description="Sign one offline DR Saadat licensing document.")
    parser.add_argument("--kind", choices=sorted(DOMAINS), required=True)
    parser.add_argument("--key-id", required=True)
    parser.add_argument(
        "--private-key",
        required=True,
        help="PEM private-key path outside this repository",
    )
    parser.add_argument("--payload", required=True, help="UTF-8 JSON object to sign")
    args = parser.parse_args()

    if not KEY_ID_PATTERN.fullmatch(args.key_id):
        parser.error("--key-id contains unsupported characters.")

    try:
        payload_path = Path(args.payload).expanduser().resolve()
        if not payload_path.is_file() or payload_path.stat().st_size > MAX_PAYLOAD_BYTES:
            raise ValueError("Payload file is missing or too large.")
        payload = json.loads(payload_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Payload must be a JSON object.")
        private_key = load_private_key(args.private_key)
        signature = private_key.sign(canonical_message(DOMAINS[args.kind], args.key_id, payload))
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"Signing failed: {exc}", file=sys.stderr)
        return 2

    envelope = {
        "key_id": args.key_id,
        "payload": payload,
        "signature": base64.urlsafe_b64encode(signature).rstrip(b"=").decode("ascii"),
    }
    print(json.dumps(envelope, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
