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
    operations.add_argument("--export-recovery-key", type=Path)
    operations.add_argument("--export-backup", type=Path)
    parser.add_argument("--export-destination", type=Path)
    parser.add_argument("--recovery-key", type=Path)
    parser.add_argument("--transfer-authorization", type=Path)
    parser.add_argument("--destination-license", type=Path)
    parser.add_argument("--target-port", type=int)
    parser.add_argument("--target-role")
    parser.add_argument("--confirm-isolated-cluster", action="store_true")
    args = parser.parse_args()
    if (args.export_backup is None) != (args.export_destination is None):
        parser.error("Backup export requires both archive and destination.")
    if args.transfer_authorization is not None or args.destination_license is not None:
        if not (
            args.rehearse
            and args.recovery_key
            and args.transfer_authorization
            and args.destination_license
        ):
            parser.error(
                "Transfer preflight requires rehearsal, source recovery capsule, transfer approval and destination license."
            )
    if args.recovery_key is not None and args.verify is None and args.rehearse is None:
        parser.error("A recovery capsule may only be used for verification or isolated rehearsal.")
    if (
        args.export_recovery_key is not None or args.recovery_key is not None
    ) and not sys.stdin.isatty():
        parser.error("Recovery-key operations require an interactive terminal.")
    if args.rehearse is not None:
        if not (
            args.confirm_isolated_cluster
            and args.target_port
            and args.target_role
            and sys.stdin.isatty()
        ):
            parser.error(
                "Rehearsal requires a confirmed isolated local cluster and interactive terminal."
            )
    elif (
        args.confirm_isolated_cluster
        or args.target_port is not None
        or args.target_role is not None
    ):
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
    from django.test.utils import override_settings

    from dr_saadat.apps.backup.recovery_key import (
        RecoveryKeyError,
        create_capsule,
        decode_backup_key,
        open_capsule,
        read_capsule,
        write_capsule,
    )
    from dr_saadat.apps.backup.services import BackupOperationError, create_backup, verify_backup
    from dr_saadat.apps.clinic.license_artifact import LicenseArtifactError
    from dr_saadat.apps.clinic.license_host import check_host_license
    from dr_saadat.apps.clinic.models import Installation

    try:
        transfer_inputs = None
        if args.transfer_authorization is not None:
            from django.contrib.auth import get_user_model
            from django.utils import timezone

            from dr_saadat.apps.backup.restore_transfer import RestoreTransferInputs
            from dr_saadat.apps.clinic.license_host import (
                configured_anchor,
                configured_license_policy,
            )
            from dr_saadat.apps.clinic.license_state import _observe, _open, _previous_revocation
            from dr_saadat.apps.clinic.revocation_artifact import (
                MAX_SNAPSHOT_BYTES,
                verify_revocation_snapshot,
            )

            installation = Installation.objects.get()
            if (
                installation.setup_state != "pending"
                or installation.license_ever_activated
                or get_user_model().objects.exists()
            ):
                raise LicenseArtifactError("restore_destination_not_fresh")
            keys, state_key, tolerance, maximum = configured_license_policy()
            anchor = configured_anchor()
            anchor.assert_matches(installation.installation_id, installation.license_state)
            record = _open(installation, state_key)
            now = _observe(record, timezone.now(), tolerance)
            with anchor.path.with_name("revocations.json").open("rb") as stream:
                snapshot = stream.read(MAX_SNAPSHOT_BYTES + 1)
            verify_revocation_snapshot(
                snapshot,
                public_keys=keys,
                effective_time=now,
                maximum_lifetime=maximum,
                previous=_previous_revocation(record),
            )
            with args.transfer_authorization.open("rb") as stream:
                authorization = stream.read(16385)
            if args.destination_license is None:
                parser.error("Destination license required.")
            with args.destination_license.open("rb") as stream:
                destination_license = stream.read(65537)
            transfer_inputs = RestoreTransferInputs(
                authorization,
                destination_license,
                snapshot,
                keys,
                installation.installation_id,
                now,
                maximum,
            )
        if args.export_backup is not None:
            from dr_saadat.apps.backup.portable_copy import export_verified_backup

            host_root = args.protected_config.resolve().parent.parent
            if args.export_destination.resolve().is_relative_to(host_root):
                raise BackupOperationError("backup_export_requires_separate_destination")
            check_host_license(allow_expired_for_read_only=True)
            digest, size = export_verified_backup(
                args.export_backup,
                args.export_destination,
                installation_id=Installation.objects.get().installation_id,
            )
            print(f"ENCRYPTED_BACKUP_EXPORTED {size} bytes | SHA-256 {digest}")
            return
        if args.export_recovery_key is not None:
            output = args.export_recovery_key.resolve()
            host_root = args.protected_config.resolve().parent.parent
            if output.suffix.lower() != ".drkey" or output.is_relative_to(host_root):
                raise RecoveryKeyError("recovery_capsule_requires_separate_destination")
            installation = Installation.objects.get()
            phrase = getpass.getpass("New backup recovery passphrase (at least 8 characters): ")
            if phrase != getpass.getpass("Confirm backup recovery passphrase: "):
                raise RecoveryKeyError("recovery_passphrase_mismatch")
            capsule = create_capsule(
                decode_backup_key(protected["BACKUP_ENCRYPTION_KEY"]),
                installation.installation_id,
                phrase,
            )
            write_capsule(output, capsule)
            print("ENCRYPTED_RECOVERY_CAPSULE_CREATED")
            return

        if args.recovery_key is not None:
            import base64

            source_id, recovered = open_capsule(
                read_capsule(args.recovery_key),
                getpass.getpass("Backup recovery passphrase: "),
            )
            # Never replace the destination Host key or modify DPAPI, license,
            # users or application configuration with the recovered source key.
            with override_settings(
                BACKUP_ENCRYPTION_KEY=base64.urlsafe_b64encode(recovered).decode("ascii")
            ):
                archive = args.verify if args.verify is not None else args.rehearse
                manifest = verify_backup(archive)
                if manifest["installation_id"] != str(source_id):
                    raise RecoveryKeyError("recovery_capsule_installation_mismatch")
                if args.rehearse is not None:
                    from dr_saadat.apps.backup.restore_rehearsal import rehearse_restore

                    if args.target_port is None or args.target_role is None:
                        parser.error("Missing isolated cluster parameters.")
                    result = rehearse_restore(
                        args.rehearse,
                        pg_restore=args.pg_dump.with_name("pg_restore.exe"),
                        port=args.target_port,
                        role=args.target_role,
                        password=getpass.getpass("Isolated PostgreSQL role password: "),
                        expected_installation_id=source_id,
                        transfer_inputs=transfer_inputs,
                    )
                    print(
                        "RECOVERY_REHEARSAL_OK "
                        f"patients={result.patient_count} users={result.user_count} "
                        f"documents={result.document_count} archived_files={result.archived_file_count}"
                    )
                    if result.verified_transfer_id is not None:
                        print(f"RESTORE_TRANSFER_PREFLIGHT_OK {result.verified_transfer_id}")
                else:
                    print("RECOVERED_KEY_BACKUP_VERIFIED")
            return

        if args.rehearse is not None:
            from dr_saadat.apps.backup.restore_rehearsal import rehearse_restore

            if args.target_port is None or args.target_role is None:
                parser.error("Missing isolated cluster parameters.")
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
        backup = create_backup(apply_retention=False)
        print(
            f"ENCRYPTED_BACKUP_VERIFIED {backup.path.name} | {backup.size_bytes} bytes | SHA-256 {backup.sha256}"
        )
    except (BackupOperationError, LicenseArtifactError, RecoveryKeyError) as exc:
        # These exception classes expose stable safe reason codes.
        raise SystemExit(f"Backup maintenance refused: {exc}") from None
    except OSError, Installation.DoesNotExist, Installation.MultipleObjectsReturned:
        raise SystemExit("Recovery or backup maintenance unavailable.") from None


if __name__ == "__main__":
    main()
