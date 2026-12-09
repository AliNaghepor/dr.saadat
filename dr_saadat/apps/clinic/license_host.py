"""Host-side licensing trust inputs and access checks.

No defaults for the state MAC key, public key set, or clock policy. The
installer must provision these through protected Host configuration before
this branch can be used as a production release.
"""

import base64
import json
import os
import re
from datetime import timedelta
from pathlib import Path
from typing import Any

from dr_saadat.apps.clinic.license_anchor import LicenseAnchor
from dr_saadat.apps.clinic.license_artifact import LicenseArtifactError, VerifiedLicense
from dr_saadat.apps.clinic.license_state import accept_or_check_license
from dr_saadat.apps.clinic.revocation_artifact import MAX_SNAPSHOT_BYTES

PRODUCT = "dr-saadat"


def _unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _decode_key(value: Any) -> bytes:
    if not isinstance(value, str) or len(value) != 44:
        raise ValueError("invalid key")
    decoded = base64.b64decode(value, validate=True)
    if len(decoded) != 32 or base64.b64encode(decoded).decode("ascii") != value:
        raise ValueError("invalid key")
    return decoded


def configured_anchor() -> LicenseAnchor:
    try:
        path = Path(os.environ["DR_LICENSE_ANCHOR_PATH"])
        key = _decode_key(os.environ.get("DR_LICENSE_STATE_KEY"))
        return LicenseAnchor(path, key)
    except (KeyError, ValueError, TypeError) as exc:
        raise LicenseArtifactError("host_license_configuration_unavailable") from exc


def configured_license_policy() -> tuple[dict[str, bytes], bytes, timedelta, timedelta]:
    try:
        raw = os.environ.get("DR_LICENSE_PUBLIC_KEYS", "")
        if len(raw) > 16384:
            raise ValueError("invalid key set")
        keys = json.loads(raw, object_pairs_hook=_unique_pairs)
        if not isinstance(keys, dict) or not keys:
            raise ValueError("invalid key set")
        if any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", k) for k in keys):
            raise ValueError("invalid key ID")
        public_keys = {key: _decode_key(value) for key, value in keys.items()}
        state_key = _decode_key(os.environ.get("DR_LICENSE_STATE_KEY"))
        tolerance = os.environ.get("DR_LICENSE_CLOCK_TOLERANCE_SECONDS", "")
        if not re.fullmatch(r"[0-9]{1,9}", tolerance):
            raise ValueError("invalid clock policy")
        clock_tolerance = timedelta(seconds=int(tolerance))
        raw_maximum = os.environ.get("DR_LICENSE_REVOCATION_MAX_SECONDS", "")
        if not re.fullmatch(r"[1-9][0-9]{0,8}", raw_maximum):
            raise ValueError("invalid revocation policy")
        revocation_maximum = timedelta(seconds=int(raw_maximum))
        if revocation_maximum > timedelta(days=365):
            raise ValueError("revocation policy exceeds 365 days")
    except (ValueError, TypeError, RecursionError, OverflowError) as exc:
        raise LicenseArtifactError("host_license_configuration_unavailable") from exc
    return public_keys, state_key, clock_tolerance, revocation_maximum


def check_host_license(
    artifact: bytes | None = None, *, allow_expired_for_read_only: bool = False
) -> VerifiedLicense:
    public_keys, state_key, clock_tolerance, revocation_maximum = configured_license_policy()
    anchor = configured_anchor()
    # Only the protected Host directory is trusted for signed snapshot input.
    # No HTTP request may supply this path or the revocation policy.
    try:
        with anchor.path.with_name("revocations.json").open("rb") as stream:
            snapshot = stream.read(MAX_SNAPSHOT_BYTES + 1)
    except FileNotFoundError:
        snapshot = None
    except OSError as exc:
        raise LicenseArtifactError("revocation_storage_unavailable") from exc
    return accept_or_check_license(
        public_keys=public_keys,
        state_key=state_key,
        expected_product=PRODUCT,
        clock_tolerance=clock_tolerance,
        artifact=artifact,
        anchor=anchor,
        revocation_artifact=snapshot,
        revocation_maximum_lifetime=revocation_maximum,
        allow_expired_for_read_only=allow_expired_for_read_only,
    )
