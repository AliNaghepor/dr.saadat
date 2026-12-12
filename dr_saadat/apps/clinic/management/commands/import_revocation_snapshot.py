"""Import a signed revocation snapshot from an authorized Host maintenance session.

Never exposed through the HTTP API. The installed API service must be stopped
during maintenance. A failed cross-resource commit deliberately fails closed.
"""

import os
import tempfile
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction
from django.utils import timezone

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.clinic.license_artifact import LicenseArtifactError
from dr_saadat.apps.clinic.license_host import configured_anchor, configured_license_policy
from dr_saadat.apps.clinic.license_state import (
    _observe,
    _open,
    _persist,
    _previous_revocation,
    _revocation_record,
)
from dr_saadat.apps.clinic.models import Installation
from dr_saadat.apps.clinic.revocation_artifact import (
    MAX_SNAPSHOT_BYTES,
    verify_revocation_snapshot,
)


class Command(BaseCommand):
    help = "Verify and install a signed revocation snapshot during Host maintenance."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--file", type=Path, required=True)

    def handle(self, *args: Any, **options: Any) -> None:
        temporary: str | None = None
        try:
            with options["file"].open("rb") as stream:
                artifact = stream.read(MAX_SNAPSHOT_BYTES + 1)
            public_keys, state_key, tolerance, maximum = configured_license_policy()
            anchor = configured_anchor()
            target = anchor.path.with_name("revocations.json")
            with transaction.atomic(durable=True):
                installation = Installation.objects.select_for_update().get()
                anchor.assert_matches(installation.installation_id, installation.license_state)
                record = _open(installation, state_key)
                effective = _observe(record, timezone.now(), tolerance)
                previous = _previous_revocation(record)
                snapshot = verify_revocation_snapshot(
                    artifact,
                    public_keys=public_keys,
                    effective_time=effective,
                    maximum_lifetime=maximum,
                    previous=previous,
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
                record = {
                    **record,
                    "observed": effective.isoformat(),
                    "revocation": _revocation_record(snapshot),
                }
                # Do not publish unverified data. Atomic replacement also
                # prevents readers from observing a partially written file.
                fd, temporary = tempfile.mkstemp(prefix=".revocations-", dir=target.parent)
                with os.fdopen(fd, "wb") as stream:
                    stream.write(artifact)
                    stream.flush()
                    os.fsync(stream.fileno())
                _persist(installation, record, state_key)
                record_event(
                    action="license.revocation_snapshot_imported",
                    module="clinic",
                    object_type="installation",
                    object_id=str(installation.installation_id),
                    after_data={
                        "version": snapshot.version,
                        "digest": snapshot.digest,
                        "valid_until": snapshot.valid_until.isoformat(),
                    },
                )
                os.replace(temporary, target)
                temporary = None
                if installation.license_state is None:
                    raise LicenseArtifactError("missing_or_corrupt_state")
                anchor.advance(installation.installation_id, installation.license_state)
        except (LicenseArtifactError, Installation.DoesNotExist, OSError) as exc:
            raise CommandError("Signed revocation import refused; check Host diagnostics.") from exc
        finally:
            if temporary is not None:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass
        self.stdout.write("REVOCATION_SNAPSHOT_IMPORTED")
