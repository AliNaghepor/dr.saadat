"""Windows Host maintenance only; not a public API or a renderer export."""

import argparse
import os
from pathlib import Path

from dr_saadat.config.windows_service import load_service_environment


def main() -> None:
    if os.name != "nt":
        raise SystemExit("Windows Host maintenance only.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protected-config", required=True, type=Path)
    parser.add_argument("--pg-dump", required=True, type=Path)
    parser.add_argument("--backup-root", required=True, type=Path)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    protected = load_service_environment(args.protected_config)
    required = {"BACKUP_ENCRYPTION_KEY", "BACKUP_STORAGE_ROOT", "DATABASE_URL"}
    if required.difference(protected):
        raise SystemExit("Protected backup configuration unavailable.")
    if not args.pg_dump.is_absolute() or not args.pg_dump.is_file():
        raise SystemExit("Installed PostgreSQL dump client unavailable.")
    if Path(protected["BACKUP_STORAGE_ROOT"]).resolve() != args.backup_root.resolve():
        raise SystemExit("Protected backup directory mismatch.")
    # Do not let inherited environment values override the protected Host
    # credentials or choose another database/dump target.
    for name in tuple(os.environ):
        if name.startswith(("DR_LICENSE_", "DR_INITIAL_SETUP_", "BACKUP_", "PG", "DJANGO_")):
            del os.environ[name]
    os.environ.update(protected)
    os.environ["BACKUP_PG_DUMP_PATH"] = str(args.pg_dump)
    os.environ["DJANGO_SETTINGS_MODULE"] = "dr_saadat.config.settings"

    import django

    django.setup()
    from dr_saadat.apps.backup.services import BackupOperationError, create_backup, verify_backup
    from dr_saadat.apps.clinic.license_artifact import LicenseArtifactError
    from dr_saadat.apps.clinic.license_host import check_host_license

    try:
        if args.verify is not None:
            # Verification is a recovery diagnostic, not activation.
            verify_backup(args.verify)
            print("ENCRYPTED_BACKUP_VERIFIED")
            return
        check_host_license(allow_expired_for_read_only=True)
        result = create_backup(apply_retention=False)
        verify_backup(result.path)
        print(f"ENCRYPTED_BACKUP_VERIFIED {result.path.name} | {result.size_bytes} bytes | SHA-256 {result.sha256}")
    except (BackupOperationError, LicenseArtifactError) as exc:
        # These exception classes expose stable safe reason codes.
        raise SystemExit(f"Backup maintenance refused: {exc}") from None


if __name__ == "__main__":
    main()
