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
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from dr_saadat.apps.clinic.license_anchor import LicenseAnchor
from dr_saadat.apps.clinic.license_artifact import (
    LicenseArtifactError,
    VerifiedLicense,
    verify_license_artifact,
)
from dr_saadat.apps.clinic.models import Installation
from dr_saadat.apps.clinic.revocation_artifact import (
    VerifiedRevocationSnapshot,
    verify_revocation_snapshot,
)


def _seal(installation: Installation, record: dict[str, Any], key: bytes) -> dict[str, Any]:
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
    if not isinstance(state, dict):
        raise LicenseArtifactError("missing_or_corrupt_state")
    try:
        record = state["record"]
        mac = state["mac"]
        if not isinstance(record, dict) or not isinstance(mac, str):
            raise ValueError
        expected = _seal(installation, record, key)["mac"]
        if not hmac.compare_digest(mac, expected):
            raise ValueError
        required = {"artifact", "license_id", "issued_at", "digest", "observed", "seen"}
        if not required.issubset(record) or set(record) - required - {"revocation"}:
            raise ValueError
        if not isinstance(record["seen"], dict):
            raise ValueError
        if record["license_id"] is None:
            if (
                installation.license_ever_activated
                or record["seen"]
                or any(record[field] is not None for field in ("artifact", "issued_at", "digest"))
                or "revocation" not in record
            ):
                raise ValueError
        elif (
            not installation.license_ever_activated
            or record["seen"].get(record["license_id"]) != record["digest"]
        ):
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
    installation.license_ever_activated = record["license_id"] is not None
    installation.save(update_fields=["license_state", "license_ever_activated"])


def _observe(record: dict[str, Any] | None, now: datetime, tolerance: timedelta) -> datetime:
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


def _previous_revocation(record: dict[str, Any] | None) -> VerifiedRevocationSnapshot | None:
    if record is None or "revocation" not in record:
        return None
    try:
        value = record["revocation"]
        return VerifiedRevocationSnapshot(
            version=value["version"],
            digest=value["digest"],
            issued_at=_stored_time(value["issued_at"]),
            valid_until=_stored_time(value["valid_until"]),
            revoked_license_ids=frozenset(UUID(item) for item in value["revoked_license_ids"]),
        )
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise LicenseArtifactError("missing_or_corrupt_state") from exc


def _revocation_record(snapshot: VerifiedRevocationSnapshot) -> dict[str, Any]:
    return {
        "version": snapshot.version,
        "digest": snapshot.digest,
        "issued_at": snapshot.issued_at.isoformat(),
        "valid_until": snapshot.valid_until.isoformat(),
        "revoked_license_ids": sorted(str(item) for item in snapshot.revoked_license_ids),
    }


def accept_or_check_license(
    *,
    public_keys: Mapping[str, bytes],
    state_key: bytes,
    expected_product: str,
    clock_tolerance: timedelta,
    artifact: bytes | None = None,
    anchor: LicenseAnchor | None = None,
    revocation_artifact: bytes | None = None,
    revocation_maximum_lifetime: timedelta | None = None,
    allow_expired_for_read_only: bool = False,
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
        # Only a previously accepted local entitlement may enter read-only mode.
        # Never accept an expired activation/renewal, even if requested by a caller.
        allow_read_only = (
            allow_expired_for_read_only
            and artifact is None
            and anchor is not None
            and record is not None
            and record["license_id"] is not None
        )
        if record is not None:
            record = {**record, "observed": effective.isoformat()}
            _persist(installation, record, state_key)
        try:
            snapshot = None
            if revocation_maximum_lifetime is not None or revocation_artifact is not None:
                if revocation_maximum_lifetime is None:
                    raise LicenseArtifactError("invalid_revocation_policy")
                if revocation_artifact is None:
                    raise LicenseArtifactError("revocation_snapshot_required")
                snapshot = verify_revocation_snapshot(
                    revocation_artifact,
                    public_keys=public_keys,
                    effective_time=effective,
                    maximum_lifetime=revocation_maximum_lifetime,
                    previous=_previous_revocation(record),
                    allow_expired_for_read_only=allow_read_only,
                )
                if record is None:
                    record = {
                        "artifact": None,
                        "license_id": None,
                        "issued_at": None,
                        "digest": None,
                        "observed": effective.isoformat(),
                        "seen": {},
                    }
                record = {**record, "revocation": _revocation_record(snapshot)}
                # Persist even before the first license and even if the license
                # is revoked or expired. A failed activation must not forget a
                # newer signed revocation snapshot.
                _persist(installation, record, state_key)
            elif record is not None and "revocation" in record:
                raise LicenseArtifactError("revocation_snapshot_required")
            if artifact is None:
                if record is None or record["license_id"] is None:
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
                allow_expired_for_read_only=allow_read_only,
            )
            if snapshot is not None:
                snapshot.require_unrevoked(verified.license_id)
            license_id = str(verified.license_id)
            seen = {} if record is None else dict(record["seen"])
            if record is not None and record["license_id"] is not None:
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
                elif prior_digest is not None or verified.issued_at <= _stored_time(
                    record["issued_at"]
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
                        **(
                            {"revocation": _revocation_record(snapshot)}
                            if snapshot is not None
                            else {}
                        ),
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
    deadline = min(verified.expires_at, verified.offline_valid_until)
    if snapshot is not None:
        deadline = min(deadline, snapshot.valid_until)
    return replace(
        verified,
        access_valid_until=deadline,
        observed_at=effective,
        revocation_valid_until=snapshot.valid_until if snapshot is not None else None,
        read_only=allow_read_only and effective >= deadline,
    )
