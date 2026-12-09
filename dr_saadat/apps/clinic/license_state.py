"""Internal transaction boundary for license acceptance and clock observations.

The caller supplies Host-only trust anchors, a state MAC key, and an explicitly
approved clock tolerance. This is not a business-API access decision: signed
revocation, recovery, machine binding and external anti-rollback anchoring
must be integrated before production enforcement.
"""

import base64
import hashlib
import hmac
import json
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from django.db import transaction
from django.utils import timezone

from dr_saadat.apps.clinic.license_anchor import LicenseAnchor
from dr_saadat.apps.clinic.license_artifact import (
    LicenseArtifactError,
    VerifiedLicense,
    verify_license_artifact,
)
from dr_saadat.apps.clinic.models import Installation


def _seal(
    installation: Installation, record: dict[str, Any], key: bytes
) -> dict[str, Any]:
    if not isinstance(key, bytes) or len(key) < 32:
        raise LicenseArtifactError("invalid_state_key")
    encoded = json.dumps(
        {"installation": str(installation.installation_id), "record": record},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("ascii")
    return {"record": record, "mac": hmac.new(key, encoded, hashlib.sha256).hexdigest()}


def _open(installation: Installation, key: bytes) -> dict[str, Any] | None:
    if not isinstance(key, bytes) or len(key) < 32:
        raise LicenseArtifactError("invalid_state_key")
    state = installation.license_state
    if state is None and not installation.license_ever_activated:
        return None
    if not installation.license_ever_activated or not isinstance(state, dict):
        raise LicenseArtifactError("missing_or_corrupt_state")
    try:
        record = state["record"]
        mac = state["mac"]
        if not isinstance(record, dict) or not isinstance(mac, str):
            raise ValueError
        expected = _seal(installation, record, key)["mac"]
        if not hmac.compare_digest(mac, expected):
            raise ValueError
        if set(record) != {"artifact", "license_id", "issued_at", "digest", "observed", "seen"}:
            raise ValueError
        if not isinstance(record["seen"], dict):
            raise ValueError
        if record["seen"].get(record["license_id"]) != record["digest"]:
            raise ValueError
        return record
    except (KeyError, TypeError, ValueError, OverflowError, RecursionError) as exc:
        raise LicenseArtifactError("missing_or_corrupt_state") from exc


def _stored_time(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.utcoffset() is None:
            raise ValueError
        return parsed
    except (ValueError, TypeError, OverflowError) as exc:
        raise LicenseArtifactError("missing_or_corrupt_state") from exc


def _persist(installation: Installation, record: dict[str, Any], key: bytes) -> None:
    installation.license_state = _seal(installation, record, key)
    installation.license_ever_activated = True
    installation.save(update_fields=["license_state", "license_ever_activated"])


def _observe(
    record: dict[str, Any] | None, now: datetime, tolerance: timedelta
) -> datetime:
    if not isinstance(tolerance, timedelta) or tolerance < timedelta(0):
        raise LicenseArtifactError("invalid_clock_policy")
    if now.utcoffset() is None:
        raise LicenseArtifactError("invalid_effective_time")
    if record is None:
        return now
    previous = _stored_time(record["observed"])
    if now < previous and previous - now > tolerance:
        raise LicenseArtifactError("clock_rollback")
    return max(now, previous)


def accept_or_check_license(
    *,
    public_keys: Mapping[str, bytes],
    state_key: bytes,
    expected_product: str,
    clock_tolerance: timedelta,
    artifact: bytes | None = None,
    anchor: LicenseAnchor | None = None,
) -> VerifiedLicense:
    """Accept an artifact or re-verify the current one under a row lock.

    No client-provided clock is accepted. A failed verification after a valid
    clock observation still commits the high-water mark. Call this outside
    another atomic block so that a caller's rollback cannot undo the observation.
    """
    failure: LicenseArtifactError | None = None
    verified: VerifiedLicense | None = None
    with transaction.atomic(durable=True):
        installation = Installation.objects.select_for_update().first()
        if installation is None:
            raise LicenseArtifactError("installation_missing")
        original_state = installation.license_state
        if anchor is not None:
            anchor.assert_matches(installation.installation_id, original_state)
        record = _open(installation, state_key)
        effective = _observe(record, timezone.now(), clock_tolerance)
        if record is not None:
            record = {**record, "observed": effective.isoformat()}
            _persist(installation, record, state_key)
        try:
            if artifact is None:
                if record is None:
                    raise LicenseArtifactError("activation_required")
                try:
                    candidate = base64.b64decode(record["artifact"], validate=True)
                except (ValueError, TypeError) as exc:
                    raise LicenseArtifactError("missing_or_corrupt_state") from exc
            else:
                candidate = artifact
            verified = verify_license_artifact(
                candidate,
                public_keys=public_keys,
                expected_product=expected_product,
                expected_installation_id=installation.installation_id,
                effective_time=effective,
            )
            license_id = str(verified.license_id)
            seen = {} if record is None else dict(record["seen"])
            if record is not None:
                prior_digest = seen.get(license_id)
                if prior_digest is not None and prior_digest != verified.payload_digest:
                    raise LicenseArtifactError("license_id_conflict")
                if artifact is None or license_id == record["license_id"]:
                    if (
                        license_id != record["license_id"]
                        or verified.payload_digest != record["digest"]
                        or verified.issued_at != _stored_time(record["issued_at"])
                    ):
                        raise LicenseArtifactError("missing_or_corrupt_state")
                elif (
                    prior_digest is not None
                    or verified.issued_at <= _stored_time(record["issued_at"])
                ):
                    raise LicenseArtifactError("stale_renewal")
            if artifact is not None:
                seen[license_id] = verified.payload_digest
                _persist(
                    installation,
                    {
                        "artifact": base64.b64encode(candidate).decode("ascii"),
                        "license_id": license_id,
                        "issued_at": verified.issued_at.isoformat(),
                        "digest": verified.payload_digest,
                        "observed": effective.isoformat(),
                        "seen": seen,
                    },
                    state_key,
                )
        except LicenseArtifactError as exc:
            failure = exc
        # The file update precedes DB commit under the same row lock. If the
        # database commit then fails, the mismatch requires explicit recovery.
        # Never silently rebuild the anchor from a potentially restored DB.
        if anchor is not None and installation.license_state != original_state:
            if installation.license_state is None:
                raise LicenseArtifactError("anchor_state_mismatch")
            anchor.advance(installation.installation_id, installation.license_state)
    if failure is not None:
        raise failure
    if verified is None:
        raise LicenseArtifactError("activation_required")
    return verified
