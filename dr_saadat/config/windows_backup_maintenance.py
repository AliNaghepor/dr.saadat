"""Windows Host maintenance only; not a public API or a renderer export."""

import argparse
import getpass
import os
import sys
from pathlib import Path

from dr_saadat.config.windows_service import load_service_environment


def main() -> None:
    if os.name != "nt":
        raise SystemExit("Windows Host maintenance only.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protected-config", required=True, type=Path)
    parser.add_argument("--pg-dump", required=True, type=Path)
    parser.add_argument("--backup-root", required=True, type=Path)
    operations = parser.add_mutually_exclusive_group()
    operations.add_argument("--verify", type=Path)
    operations.add_argument("--rehearse", type=Path)
    parser.add_argument("--target-port", type=int)
    parser.add_argument("--target-role")
    parser.add_argument("--confirm-isolated-cluster", action="store_true")
    args = parser.parse_args()
    if args.rehearse is not None:
        if not (args.confirm_isolated_cluster and args.target_port and args.target_role and sys.stdin.isatty()):
            parser.error("Rehearsal requires a confirmed isolated local cluster and interactive terminal.")
    elif args.confirm_isolated_cluster or args.target_port is not None or args.target_role is not None:
        parser.error("Rehearsal options require --rehearse.")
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
        if args.rehearse is not None:
            from dr_saadat.apps.backup.restore_rehearsal import rehearse_restore

            result = rehearse_restore(
                args.rehearse,
                pg_restore=args.pg_dump.with_name("pg_restore.exe"),
                port=args.target_port,
                role=args.target_role,
                password=getpass.getpass("Isolated PostgreSQL role password: "),
            )
            print(
                "RESTORE_REHEARSAL_OK "
                f"patients={result.patient_count} users={result.user_count} "
                f"documents={result.document_count} archived_files={result.archived_file_count}"
            )
            return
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
