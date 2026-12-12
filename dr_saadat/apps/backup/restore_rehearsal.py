"""Non-destructive restore rehearsal on an empty, separate local PostgreSQL cluster.

Never attaches a restored database to the live application, changes its settings,
restores licensing authority, or extracts documents into the live document tree.
"""

import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypedDict
from uuid import UUID, uuid4

import psycopg
from django.conf import settings
from django.db import connection
from psycopg import sql

from dr_saadat.apps.backup.restore_transfer import RestoreTransferInputs, verify_restored_transfer
from dr_saadat.apps.backup.services import (
    BACKUP_SUFFIX,
    BackupIntegrityError,
    BackupOperationError,
    _decrypt_file,
    _private_directory,
    _sha256_file,
    _verify_payload_archive,
)


@dataclass(frozen=True)
class RehearsalResult:
    patient_count: int
    document_count: int
    user_count: int
    archived_file_count: int
    verified_transfer_id: UUID | None = None


def _validate_target(port: int, role: str) -> None:
    source = connection.settings_dict
    if str(source.get("HOST")) not in {"127.0.0.1", "localhost", "::1"}:
        raise BackupOperationError("rehearsal_requires_local_source_configuration")
    try:
        source_port = int(source.get("PORT") or 5432)
    except TypeError, ValueError:
        raise BackupOperationError("rehearsal_source_port_invalid") from None
    if type(port) is not int or not 1 <= port <= 65535 or port == source_port:
        raise BackupOperationError("rehearsal_requires_separate_postgresql_port")
    if not isinstance(role, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", role):
        raise BackupOperationError("rehearsal_role_invalid")
    if role in {"postgres", str(source.get("USER"))} or role.startswith("pg_"):
        raise BackupOperationError("rehearsal_requires_dedicated_role")


def _require_empty_cluster(admin: Any, port: int, role: str) -> None:
    with admin.cursor() as cursor:
        cursor.execute(
            "SELECT current_database(), session_user, inet_server_port(), "
            "current_setting('server_version_num')::integer"
        )
        database, identity, server_port, version = cursor.fetchone()
        if (database, identity, server_port) != ("postgres", role, port) or version // 10000 != 18:
            raise BackupOperationError("rehearsal_target_identity_invalid")
        cursor.execute(
            "SELECT rolcreatedb, rolsuper, rolcreaterole, rolreplication, rolbypassrls "
            "FROM pg_catalog.pg_roles WHERE rolname = session_user"
        )
        if cursor.fetchone() != (True, False, False, False, False):
            raise BackupOperationError("rehearsal_target_role_unsafe")
        cursor.execute(
            "SELECT datname FROM pg_catalog.pg_database "
            "WHERE NOT datistemplate AND datname <> 'postgres'"
        )
        if cursor.fetchone() is not None:
            raise BackupOperationError("rehearsal_target_cluster_not_empty")


def _document_parts(relative: str) -> tuple[str, ...]:
    """Accept only unambiguous portable paths, including on Windows NTFS."""
    parts = tuple(relative.split("/"))
    for part in parts:
        if (
            not part
            or part in {".", ".."}
            or part.endswith((" ", "."))
            or any(ord(char) < 32 or char in r'<>:"\|?*' for char in part)
            or re.fullmatch(
                r"(?i)(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]|CONIN\$|CONOUT\$)",
                part.split(".", 1)[0].rstrip(" "),
            )
        ):
            raise BackupIntegrityError("restore_document_path_unsafe")
    return parts


def _stage_documents(payload: Path, manifest: dict[str, Any], destination: Path) -> None:
    """Materialize verified files only in a new private rehearsal directory."""
    # Validate all names and their directory prefixes before any output.
    expected: dict[str, tuple[Path, str, int]] = {}
    prefixes: dict[tuple[str, ...], tuple[str, ...]] = {}
    files: set[tuple[str, ...]] = set()
    directories: set[tuple[str, ...]] = set()
    for entry in manifest["documents"]:
        relative = entry["path"]
        parts = _document_parts(relative)
        folded = tuple(unicodedata.normalize("NFC", part).casefold() for part in parts)
        for length in range(1, len(parts) + 1):
            prefix = folded[:length]
            original = parts[:length]
            prior = prefixes.setdefault(prefix, original)
            if prior != original or (length < len(parts) and prefix in files):
                raise BackupIntegrityError("restore_document_path_collision")
            if length < len(parts):
                directories.add(prefix)
        if folded in files or folded in directories:
            raise BackupIntegrityError("restore_document_path_collision")
        files.add(folded)
        expected["documents/" + relative] = (
            destination.joinpath(*parts),
            entry["sha256"],
            entry["size_bytes"],
        )

    # Destination is created exclusively under a private TemporaryDirectory;
    # neither archive paths nor the caller can select the live documents root.
    destination.mkdir(mode=0o700, exist_ok=False)
    seen: set[str] = set()
    with tarfile.open(payload, mode="r|gz") as archive:
        for member in archive:
            if member.name not in expected:
                continue
            if member.name in seen or not member.isfile() or member.issym() or member.islnk():
                raise BackupIntegrityError("restore_document_member_invalid")
            target, digest, size = expected[member.name]
            if member.size != size:
                raise BackupIntegrityError("restore_document_integrity_failed")
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            stream = archive.extractfile(member)
            if stream is None:
                raise BackupIntegrityError("restore_document_member_invalid")
            with stream, target.open("xb") as output:
                shutil.copyfileobj(stream, output)
                output.flush()
                os.fsync(output.fileno())
            if _sha256_file(target) != (digest, size):
                raise BackupIntegrityError("restore_document_integrity_failed")
            seen.add(member.name)
    if seen != set(expected):
        raise BackupIntegrityError("restore_document_member_missing")


def _reconcile(cursor: Any, manifest: dict[str, Any]) -> RehearsalResult:
    cursor.execute("SELECT installation_id::text FROM public.clinic_installation")
    if cursor.fetchall() != [(manifest["installation_id"],)]:
        raise BackupIntegrityError("restored_installation_identity_mismatch")
    archived = {
        item["path"]: (item["sha256"], item["size_bytes"]) for item in manifest["documents"]
    }
    cursor.execute("SELECT storage_key, sha256, size_bytes FROM public.documents_patientdocument")
    count = 0
    for path, digest, size in cursor:
        if archived.get(path) != (digest, size):
            raise BackupIntegrityError("restored_document_catalogue_mismatch")
        count += 1
    cursor.execute("SELECT count(*) FROM public.patients_patient")
    patients = int(cursor.fetchone()[0])
    cursor.execute("SELECT count(*) FROM public.auth_user")
    users = int(cursor.fetchone()[0])
    return RehearsalResult(patients, count, users, len(archived))


class _ConnectionOptions(TypedDict):
    host: str
    hostaddr: str
    port: int
    user: str
    password: str
    connect_timeout: int
    sslmode: str
    options: str


def rehearse_restore(
    backup: Path,
    *,
    pg_restore: Path,
    port: int,
    role: str,
    password: str,
    expected_installation_id: UUID | None = None,
    transfer_inputs: RestoreTransferInputs | None = None,
) -> RehearsalResult:
    """Authenticate and restore into a newly created disposable DB, then drop it.

    Operator must provision an empty, local PostgreSQL 18 instance with a
    dedicated CREATEDB-only role. No existing database is ever selected as
    the restore destination, and no caller-supplied database name is accepted.
    """
    _validate_target(port, role)
    if not password or not isinstance(password, str) or "\x00" in password:
        raise BackupOperationError("rehearsal_password_required")
    if not pg_restore.is_absolute() or not pg_restore.is_file():
        raise BackupOperationError("rehearsal_restore_client_missing")
    if backup.is_symlink() or not backup.is_file() or backup.suffix.lower() != BACKUP_SUFFIX:
        raise BackupOperationError("rehearsal_backup_invalid")
    name = "dr_rehearsal_" + uuid4().hex
    # libpq receives only a loopback endpoint and a dedicated target identity.
    options: _ConnectionOptions = {
        "host": "127.0.0.1",
        "hostaddr": "127.0.0.1",
        "port": port,
        "user": role,
        "password": password,
        "connect_timeout": 5,
        "sslmode": "disable",
        "options": "",
    }
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("PG")}
    # Do not expose protected Host or vendor configuration to pg_restore.
    env = {
        key: value
        for key, value in env.items()
        if not key.upper().startswith(("DR_LICENSE_", "DR_INITIAL_SETUP_", "BACKUP_", "DJANGO_"))
        and key.upper() != "DATABASE_URL"
    }
    env["PGPASSWORD"] = password
    try:
        root = _private_directory(Path(settings.BACKUP_STORAGE_ROOT))
        with tempfile.TemporaryDirectory(prefix=".restore-rehearsal-", dir=root) as work:
            payload = Path(work) / "payload.tar.gz"
            dump = Path(work) / "database.dump"
            archive_digest = None
            if transfer_inputs is not None:
                # The exact encrypted bytes hashed must be the same bytes
                # decrypted; do not hash and reopen a mutable external file.
                staged_archive = Path(work) / "source.drsb"
                with backup.open("rb") as source, staged_archive.open("xb") as target:
                    shutil.copyfileobj(source, target)
                archive_digest, _ = _sha256_file(staged_archive)
                _decrypt_file(staged_archive, payload)
            else:
                _decrypt_file(backup, payload)
            manifest = _verify_payload_archive(payload)
            if expected_installation_id is not None and manifest["installation_id"] != str(
                expected_installation_id
            ):
                raise BackupIntegrityError("recovery_capsule_installation_mismatch")
            # Extract exactly one verified regular member, never extractall.
            with tarfile.open(payload, mode="r:gz") as archive:
                stream = archive.extractfile("database.dump")
                if stream is None:
                    raise BackupIntegrityError("backup_database_dump_missing")
                with stream, dump.open("xb") as target:
                    shutil.copyfileobj(stream, target)
            expected = manifest["database_dump"]
            if _sha256_file(dump) != (expected["sha256"], expected["size_bytes"]):
                raise BackupIntegrityError("backup_database_dump_integrity_failed")

            _stage_documents(payload, manifest, Path(work) / "restored-documents")

            with psycopg.connect(dbname="postgres", autocommit=True, **options) as admin:
                _require_empty_cluster(admin, port, role)
                # CREATE, not DROP IF EXISTS or --clean: a collision aborts.
                admin.execute(
                    sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(name))
                )
                try:
                    restored = subprocess.run(
                        [
                            str(pg_restore),
                            "--no-password",
                            "--no-owner",
                            "--no-acl",
                            "--exit-on-error",
                            "--single-transaction",
                            "--host=127.0.0.1",
                            f"--port={port}",
                            f"--username={role}",
                            f"--dbname={name}",
                            str(dump),
                        ],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        check=False,
                        timeout=int(settings.BACKUP_DUMP_TIMEOUT_SECONDS),
                        env=env,
                    )
                    if restored.returncode != 0:
                        raise BackupOperationError("rehearsal_pg_restore_failed")
                    with psycopg.connect(dbname=name, **options) as test_db:
                        with test_db.cursor() as cursor:
                            cursor.execute("SET TRANSACTION READ ONLY")
                            result = _reconcile(cursor, manifest)
                            if transfer_inputs is not None:
                                if archive_digest is None:
                                    raise BackupIntegrityError("restore_archive_digest_missing")
                                cursor.execute(
                                    "SELECT license_state, license_ever_activated "
                                    "FROM public.clinic_installation"
                                )
                                row = cursor.fetchone()
                                if row is None:
                                    raise BackupIntegrityError(
                                        "restore_source_license_state_invalid"
                                    )
                                state, activated = row
                                if activated is not True:
                                    raise BackupIntegrityError(
                                        "restore_source_license_state_invalid"
                                    )
                                transfer = verify_restored_transfer(
                                    inputs=transfer_inputs,
                                    source_id=UUID(manifest["installation_id"]),
                                    source_state=state,
                                    backup_sha256=archive_digest,
                                )
                                result = RehearsalResult(
                                    result.patient_count,
                                    result.document_count,
                                    result.user_count,
                                    result.archived_file_count,
                                    transfer.transfer_id,
                                )
                    return result
                finally:
                    # Only the unpredictable name created successfully by this
                    # invocation may be dropped. Never force other sessions off.
                    try:
                        admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
                    except psycopg.Error:
                        raise BackupOperationError("rehearsal_cleanup_failed") from None
    except BackupOperationError:
        raise
    except psycopg.Error, OSError, tarfile.TarError, subprocess.TimeoutExpired:
        raise BackupOperationError("rehearsal_failed") from None
