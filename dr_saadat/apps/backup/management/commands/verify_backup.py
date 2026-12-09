from typing import Any

from django.core.management.base import BaseCommand, CommandError

from dr_saadat.apps.backup.services import BackupOperationError, verify_backup


class Command(BaseCommand):
    help = "Authenticate and verify an encrypted portable backup without restoring it."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("backup_file", type=str)

    def handle(self, *args: object, **options: object) -> None:
        backup_file = str(options["backup_file"])
        try:
            manifest = verify_backup(backup_file)
        except BackupOperationError as exc:
            self.stderr.write(self.style.ERROR(f"Backup verification failed: {exc.reason_code}"))
            raise CommandError("Encrypted backup verification failed.") from None

        document_count = manifest["document_count"]
        self.stdout.write(
            self.style.SUCCESS(
                "Backup integrity verified: "
                f"installation {manifest['installation_id']} | "
                f"created {manifest['created_at']} | {document_count} documents"
            )
        )
