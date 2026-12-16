"""Provision or verify the external anchor from the trusted installer only."""

from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction

from dr_saadat.apps.clinic.license_artifact import LicenseArtifactError
from dr_saadat.apps.clinic.license_host import configured_anchor
from dr_saadat.apps.clinic.models import Installation


class Command(BaseCommand):
    help = "Check external license anchor; optionally initialize a new unlicensed installation."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--initialize-fresh", action="store_true")

    def handle(self, *args: Any, **options: Any) -> None:
        try:
            anchor = configured_anchor()
            with transaction.atomic(durable=True):
                installation = Installation.objects.select_for_update().get()
                if options["initialize_fresh"]:
                    if (
                        installation.setup_state != "pending"
                        or installation.license_ever_activated
                        or installation.license_state is not None
                    ):
                        raise CommandError("Fresh anchor initialization refused.")
                    anchor.initialize(installation.installation_id)
                anchor.assert_matches(installation.installation_id, installation.license_state)
        except (LicenseArtifactError, Installation.DoesNotExist) as exc:
            raise CommandError("External license anchor unavailable or inconsistent.") from exc
        self.stdout.write("LICENSE_ANCHOR_OK")
