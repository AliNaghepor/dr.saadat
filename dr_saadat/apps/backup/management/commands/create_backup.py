from django.core.management.base import BaseCommand, CommandError

from dr_saadat.apps.backup.services import BackupOperationError, create_backup


class Command(BaseCommand):
    help = "Create an encrypted PostgreSQL and private-document backup."

    def handle(self, *args: object, **options: object) -> None:
        try:
            result = create_backup()
        except BackupOperationError as exc:
            self.stderr.write(self.style.ERROR(f"Backup failed: {exc.reason_code}"))
            raise CommandError("Encrypted backup creation failed.") from None

        self.stdout.write(
            self.style.SUCCESS(
                "Backup created and encrypted: "
                f"{result.path.name} | {result.size_bytes} bytes | "
                f"SHA-256 {result.sha256} | {result.document_count} documents"
            )
        )
