"""Authenticated external license anchor, stored outside PostgreSQL backups.

The installer must create the initial anchor exactly once in a Host-only,
ACL-protected directory. The runtime never recreates missing anchors.
A filesystem write preceding a database commit deliberately fails closed
if a crash separates the two durable writes. Recovery must reconcile them
using an explicitly authorized process, not automatically accept stale data.
"""

import hashlib
import hmac
import json
import os
import tempfile
from pathlib import Path
from typing import Any
from uuid import UUID

from dr_saadat.apps.clinic.license_artifact import LicenseArtifactError, _unique_object

_MAX_ANCHOR_BYTES = 4096


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).encode("ascii")


class LicenseAnchor:
    def __init__(self, path: Path, key: bytes) -> None:
        if not path.is_absolute() or not isinstance(key, bytes) or len(key) != 32:
            raise LicenseArtifactError("invalid_anchor_configuration")
        self.path = path
        self.key = key

    def _value(self, installation_id: UUID, state: dict[str, Any] | None) -> bytes:
        record = {
            "version": 1,
            "installation_id": str(installation_id),
            "state_digest": None
            if state is None
            else hashlib.sha256(_canonical(state)).hexdigest(),
        }
        mac = hmac.new(
            self.key, b"dr-license-anchor-v1\x00" + _canonical(record), hashlib.sha256
        ).hexdigest()
        return _canonical({"record": record, "mac": mac})

    def assert_matches(self, installation_id: UUID, state: dict[str, Any] | None) -> None:
        try:
            with self.path.open("rb") as stream:
                raw = stream.read(_MAX_ANCHOR_BYTES + 1)
            if not raw or len(raw) > _MAX_ANCHOR_BYTES:
                raise ValueError
            # Reject noncanonical, duplicate-key, or modified content.
            parsed = json.loads(raw, object_pairs_hook=_unique_object)
            if _canonical(parsed) != raw:
                raise ValueError
            if not hmac.compare_digest(raw, self._value(installation_id, state)):
                raise LicenseArtifactError("anchor_state_mismatch")
        except LicenseArtifactError:
            raise
        except (OSError, ValueError, TypeError, RecursionError, OverflowError) as exc:
            raise LicenseArtifactError("anchor_missing_or_corrupt") from exc

    def initialize(self, installation_id: UUID) -> None:
        """Explicit provisioning only; never overwrite any existing anchor."""
        try:
            with self.path.open("xb") as stream:
                stream.write(self._value(installation_id, None))
                stream.flush()
                os.fsync(stream.fileno())
        except OSError as exc:
            raise LicenseArtifactError("anchor_initialization_failed") from exc

    def advance(self, installation_id: UUID, state: dict[str, Any]) -> None:
        """Replace an existing anchor atomically inside the DB row-lock boundary."""
        temp: str | None = None
        try:
            if not self.path.is_file():
                raise OSError("anchor unavailable")
            fd, temp = tempfile.mkstemp(prefix=".license-anchor-", dir=self.path.parent)
            with os.fdopen(fd, "wb") as stream:
                stream.write(self._value(installation_id, state))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, self.path)
            temp = None
            if os.name == "posix":
                directory = os.open(self.path.parent, os.O_RDONLY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
        except OSError as exc:
            raise LicenseArtifactError("anchor_write_failed") from exc
        finally:
            if temp is not None:
                try:
                    os.unlink(temp)
                except OSError:
                    pass
