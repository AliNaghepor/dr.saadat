"""Encrypted, portable PostgreSQL and private-document backups."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import shutil
import stat
import subprocess
import tarfile
import tempfile
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from django.conf import settings
from django.db import connection

from dr_saadat.apps.clinic.models.installation import Installation
from dr_saadat.apps.documents.models import PatientDocument
from dr_saadat.apps.documents.storage import assert_storage_outside_application

LOGGER = logging.getLogger("dr_saadat.backup")

MAGIC = b"DRSAADAT"
FORMAT_VERSION = 1
SALT_SIZE = 16
NONCE_SIZE = 12
TAG_SIZE = 16
HEADER_SIZE = len(MAGIC) + 1 + SALT_SIZE + NONCE_SIZE
CHUNK_SIZE = 1024 * 1024
KEY_INFO = b"dr-saadat-backup-encryption-v1"
BACKUP_SUFFIX = ".drsb"


class BackupOperationError(Exception):
    """A safe, non-sensitive backup failure with a stable reason code."""

    def __init__(self, reason_code: str) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code


class BackupIntegrityError(BackupOperationError):
    """An encrypted backup is malformed, tampered with, or internally inconsistent."""


@dataclass(frozen=True)
class BackupResult:
    path: Path
    size_bytes: int
    sha256: str
    document_count: int
    installation_id: str
    created_at: str


def _private_directory(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or not path.is_dir():
        raise BackupOperationError("backup_storage_not_private_directory")
    try:
        path.chmod(0o700)
    except OSError:
        # Windows ACLs are the production access-control boundary; POSIX mode bits
        # are still applied on platforms that support them.
        if os.name != "nt":
            raise BackupOperationError("backup_storage_permissions_failed") from None
    return path.resolve()


def _configured_master_key() -> bytes:
    raw_value = str(getattr(settings, "BACKUP_ENCRYPTION_KEY", "")).strip()
    if not raw_value or any(character.isspace() for character in raw_value):
        raise BackupOperationError("backup_encryption_key_missing")
    try:
        encoded = raw_value.encode("ascii")
        padded = encoded + b"=" * (-len(encoded) % 4)
        key = base64.b64decode(padded, altchars=b"-_", validate=True)
    except UnicodeEncodeError, ValueError:
        raise BackupOperationError("backup_encryption_key_invalid") from None
    if len(key) != 32:
        raise BackupOperationError("backup_encryption_key_invalid")
    return key


def _derive_key(master_key: bytes, salt: bytes) -> bytes:
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        info=KEY_INFO,
    ).derive(master_key)


def _sha256_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as source:
        while chunk := source.read(CHUNK_SIZE):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _copy_document_snapshot(source_root: Path, destination_root: Path) -> list[dict[str, Any]]:
    """Copy regular files into a stable snapshot and hash the exact copied bytes."""
    records: list[dict[str, Any]] = []
    destination_root.mkdir(mode=0o700, parents=True, exist_ok=True)

    if not source_root.exists():
        return records
    if source_root.is_symlink() or not source_root.is_dir():
        raise BackupOperationError("document_storage_invalid")

    for source in sorted(source_root.rglob("*")):
        if source.is_symlink():
            raise BackupOperationError("document_storage_contains_symlink")
        relative = source.relative_to(source_root)
        relative_posix = PurePosixPath(*relative.parts)
        if relative_posix.is_absolute() or ".." in relative_posix.parts:
            raise BackupOperationError("document_storage_path_invalid")

        target = destination_root.joinpath(*relative.parts)
        if source.is_dir():
            target.mkdir(mode=0o700, parents=True, exist_ok=True)
            continue
        if not source.is_file():
            raise BackupOperationError("document_storage_contains_unsupported_entry")

        before = source.stat()
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        digest = hashlib.sha256()
        copied = 0
        with source.open("rb") as input_file, target.open("xb") as output_file:
            while chunk := input_file.read(CHUNK_SIZE):
                output_file.write(chunk)
                digest.update(chunk)
                copied += len(chunk)
            output_file.flush()
            os.fsync(output_file.fileno())
        after = source.stat()
        if (
            copied != before.st_size
            or before.st_size != after.st_size
            or before.st_mtime_ns != after.st_mtime_ns
            or not stat.S_ISREG(after.st_mode)
        ):
            raise BackupOperationError("document_changed_during_backup")
        try:
            target.chmod(0o600)
        except OSError:
            if os.name != "nt":
                raise BackupOperationError("backup_snapshot_permissions_failed") from None
        records.append(
            {
                "path": relative_posix.as_posix(),
                "size_bytes": copied,
                "sha256": digest.hexdigest(),
            }
        )
    return records


def _dump_database(destination: Path) -> None:
    # Use the active connection configuration so test runners always dump their isolated DB.
    database = connection.settings_dict
    if database.get("ENGINE") != "django.db.backends.postgresql":
        raise BackupOperationError("backup_requires_postgresql")

    executable = str(getattr(settings, "BACKUP_PG_DUMP_PATH", "pg_dump")).strip() or "pg_dump"
    executable_exists = (
        Path(executable).is_file() if os.path.dirname(executable) else shutil.which(executable)
    )
    if not executable_exists:
        raise BackupOperationError("pg_dump_not_installed")

    command = [
        executable,
        "--no-password",
        "--format=custom",
        "--compress=6",
        "--no-owner",
        "--no-acl",
        "--file",
        str(destination),
        "--host",
        str(database.get("HOST") or "localhost"),
        "--port",
        str(database.get("PORT") or "5432"),
        "--username",
        str(database.get("USER") or ""),
        "--dbname",
        str(database.get("NAME") or ""),
    ]
    environment = os.environ.copy()
    password = str(database.get("PASSWORD") or "")
    if password:
        environment["PGPASSWORD"] = password
    else:
        environment.pop("PGPASSWORD", None)

    options = database.get("OPTIONS")
    if isinstance(options, dict):
        for option_name, option_value in options.items():
            if option_name in {"pool", "application_name"} or option_value is None:
                continue
            if option_name == "options":
                # Backups may legitimately run longer than the API's interactive
                # statement timeout. Keep the existing connection options but do
                # not let the normal request timeout truncate a full database dump.
                environment["PGOPTIONS"] = f"{option_value} -c statement_timeout=0".strip()
            elif option_name == "connect_timeout":
                environment["PGCONNECT_TIMEOUT"] = str(option_value)
            elif option_name.isidentifier():
                environment[f"PG{option_name.upper()}"] = str(option_value)

    try:
        completed = subprocess.run(
            command,
            check=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=int(settings.BACKUP_DUMP_TIMEOUT_SECONDS),
            env=environment,
        )
    except subprocess.TimeoutExpired:
        raise BackupOperationError("database_dump_timeout") from None
    except OSError:
        raise BackupOperationError("pg_dump_execution_failed") from None

    if completed.returncode != 0:
        raise BackupOperationError("database_dump_failed")
    if not destination.is_file() or destination.stat().st_size == 0:
        raise BackupOperationError("database_dump_empty")


def _make_payload_archive(
    *,
    archive_path: Path,
    database_dump: Path,
    document_snapshot: Path,
    manifest: dict[str, Any],
) -> None:
    manifest_path = archive_path.parent / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    try:
        with tarfile.open(archive_path, mode="w:gz", compresslevel=6) as archive:
            archive.add(database_dump, arcname="database.dump", recursive=False)
            archive.add(manifest_path, arcname="manifest.json", recursive=False)
            archive.add(document_snapshot, arcname="documents", recursive=True)
    except OSError, tarfile.TarError:
        raise BackupOperationError("backup_archive_creation_failed") from None


def _encrypt_file(source_path: Path, destination_path: Path) -> tuple[str, int]:
    salt = os.urandom(SALT_SIZE)
    nonce = os.urandom(NONCE_SIZE)
    header = MAGIC + bytes([FORMAT_VERSION]) + salt + nonce
    encryptor = Cipher(
        algorithms.AES(_derive_key(_configured_master_key(), salt)),
        modes.GCM(nonce),
    ).encryptor()
    encryptor.authenticate_additional_data(header)

    digest = hashlib.sha256()
    written = 0
    try:
        with source_path.open("rb") as source, destination_path.open("xb") as destination:
            destination.write(header)
            digest.update(header)
            written += len(header)
            while chunk := source.read(CHUNK_SIZE):
                encrypted = encryptor.update(chunk)
                destination.write(encrypted)
                digest.update(encrypted)
                written += len(encrypted)
            tail = encryptor.finalize()
            destination.write(tail)
            digest.update(tail)
            written += len(tail)
            destination.write(encryptor.tag)
            digest.update(encryptor.tag)
            written += len(encryptor.tag)
            destination.flush()
            os.fsync(destination.fileno())
    except OSError:
        raise BackupOperationError("backup_encryption_write_failed") from None

    try:
        destination_path.chmod(0o600)
    except OSError:
        if os.name != "nt":
            raise BackupOperationError("backup_permissions_failed") from None
    return digest.hexdigest(), written


def _decrypt_file(source_path: Path, destination_path: Path) -> None:
    master_key = _configured_master_key()
    try:
        total_size = source_path.stat().st_size
        if total_size <= HEADER_SIZE + TAG_SIZE:
            raise BackupIntegrityError("backup_file_truncated")
        with source_path.open("rb") as source:
            header = source.read(HEADER_SIZE)
            if (
                len(header) != HEADER_SIZE
                or header[: len(MAGIC)] != MAGIC
                or header[len(MAGIC)] != FORMAT_VERSION
            ):
                raise BackupIntegrityError("backup_format_unsupported")
            offset = len(MAGIC) + 1
            salt = header[offset : offset + SALT_SIZE]
            nonce = header[offset + SALT_SIZE : offset + SALT_SIZE + NONCE_SIZE]
            source.seek(-TAG_SIZE, os.SEEK_END)
            tag = source.read(TAG_SIZE)
            ciphertext_size = total_size - HEADER_SIZE - TAG_SIZE
            source.seek(HEADER_SIZE)

            decryptor = Cipher(
                algorithms.AES(_derive_key(master_key, salt)),
                modes.GCM(nonce, tag),
            ).decryptor()
            decryptor.authenticate_additional_data(header)
            remaining = ciphertext_size
            with destination_path.open("xb") as destination:
                while remaining:
                    chunk = source.read(min(CHUNK_SIZE, remaining))
                    if not chunk:
                        raise BackupIntegrityError("backup_file_truncated")
                    remaining -= len(chunk)
                    destination.write(decryptor.update(chunk))
                try:
                    destination.write(decryptor.finalize())
                except InvalidTag:
                    raise BackupIntegrityError("backup_authentication_failed") from None
                destination.flush()
                os.fsync(destination.fileno())
    except BackupOperationError:
        destination_path.unlink(missing_ok=True)
        raise
    except OSError, ValueError:
        destination_path.unlink(missing_ok=True)
        raise BackupIntegrityError("backup_file_unreadable") from None


def _safe_member_name(name: str) -> bool:
    if "\\" in name or "\x00" in name:
        return False
    path = PurePosixPath(name)
    return not path.is_absolute() and ".." not in path.parts


def _hash_tar_member(archive: tarfile.TarFile, member: tarfile.TarInfo) -> tuple[str, int]:
    input_file = archive.extractfile(member)
    if input_file is None:
        raise BackupIntegrityError("backup_archive_member_unreadable")
    digest = hashlib.sha256()
    size = 0
    with input_file:
        while chunk := input_file.read(CHUNK_SIZE):
            digest.update(chunk)
            size += len(chunk)
    if size != member.size:
        raise BackupIntegrityError("backup_archive_member_size_mismatch")
    return digest.hexdigest(), size


def _verify_payload_archive(payload_path: Path) -> dict[str, Any]:
    try:
        with tarfile.open(payload_path, mode="r:gz") as archive:
            members = archive.getmembers()
            names: set[str] = set()
            regular_files: dict[str, tarfile.TarInfo] = {}
            for member in members:
                if not _safe_member_name(member.name) or member.name in names:
                    raise BackupIntegrityError("backup_archive_path_invalid")
                names.add(member.name)
                if member.issym() or member.islnk() or member.isdev() or member.isfifo():
                    raise BackupIntegrityError("backup_archive_special_file_rejected")
                if member.isfile():
                    regular_files[member.name] = member
                elif not member.isdir():
                    raise BackupIntegrityError("backup_archive_member_type_invalid")
                if member.name not in {"database.dump", "manifest.json", "documents"} and not (
                    member.name.startswith("documents/")
                ):
                    raise BackupIntegrityError("backup_archive_unexpected_member")

            manifest_member = regular_files.get("manifest.json")
            database_member = regular_files.get("database.dump")
            if manifest_member is None or database_member is None:
                raise BackupIntegrityError("backup_archive_required_member_missing")
            if manifest_member.size > 2 * 1024 * 1024:
                raise BackupIntegrityError("backup_manifest_too_large")
            manifest_stream = archive.extractfile(manifest_member)
            if manifest_stream is None:
                raise BackupIntegrityError("backup_manifest_unreadable")
            with manifest_stream:
                manifest_value = json.loads(manifest_stream.read().decode("utf-8"))
            if (
                not isinstance(manifest_value, dict)
                or type(manifest_value.get("format_version")) is not int
                or manifest_value.get("format_version") != FORMAT_VERSION
                or manifest_value.get("product") != "dr-saadat"
            ):
                raise BackupIntegrityError("backup_manifest_invalid")

            database_info = manifest_value.get("database_dump")
            if not isinstance(database_info, dict):
                raise BackupIntegrityError("backup_manifest_database_invalid")
            database_hash, database_size = _hash_tar_member(archive, database_member)
            if (
                database_info.get("sha256") != database_hash
                or database_info.get("size_bytes") != database_size
                or database_size <= 0
            ):
                raise BackupIntegrityError("backup_database_dump_integrity_failed")

            files_value = manifest_value.get("documents")
            if not isinstance(files_value, list) or manifest_value.get("document_count") != len(
                files_value
            ):
                raise BackupIntegrityError("backup_manifest_documents_invalid")
            expected_documents: set[str] = set()
            for item in files_value:
                if not isinstance(item, dict):
                    raise BackupIntegrityError("backup_manifest_document_entry_invalid")
                relative = item.get("path")
                if not isinstance(relative, str) or not _safe_member_name(relative):
                    raise BackupIntegrityError("backup_manifest_document_path_invalid")
                member_name = f"documents/{relative}"
                if member_name in expected_documents:
                    raise BackupIntegrityError("backup_manifest_duplicate_document")
                expected_documents.add(member_name)
                document_member = regular_files.get(member_name)
                if document_member is None:
                    raise BackupIntegrityError("backup_document_missing")
                document_hash, document_size = _hash_tar_member(archive, document_member)
                if item.get("sha256") != document_hash or item.get("size_bytes") != document_size:
                    raise BackupIntegrityError("backup_document_integrity_failed")

            actual_documents = {name for name in regular_files if name.startswith("documents/")}
            if actual_documents != expected_documents:
                raise BackupIntegrityError("backup_document_manifest_mismatch")

            installation_id = manifest_value.get("installation_id")
            created_at = manifest_value.get("created_at")
            try:
                uuid.UUID(str(installation_id))
                datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
            except ValueError, TypeError:
                raise BackupIntegrityError("backup_manifest_identity_invalid") from None
            return manifest_value
    except BackupOperationError:
        raise
    except OSError, tarfile.TarError, UnicodeDecodeError, json.JSONDecodeError:
        raise BackupIntegrityError("backup_archive_unreadable") from None


def _validate_document_catalogue(snapshot: list[dict[str, Any]]) -> None:
    copied = {str(item["path"]): item for item in snapshot}
    for storage_key, expected_hash, expected_size in PatientDocument.objects.values_list(
        "storage_key", "sha256", "size_bytes"
    ):
        relative = PurePosixPath(str(storage_key))
        if not _safe_member_name(relative.as_posix()):
            raise BackupOperationError("document_storage_path_invalid")
        actual = copied.get(relative.as_posix())
        if actual is None:
            raise BackupOperationError("document_record_file_missing")
        if actual["sha256"] != expected_hash or actual["size_bytes"] != expected_size:
            raise BackupOperationError("document_record_file_mismatch")


def _apply_retention(root: Path, keep_count: int) -> None:
    candidates = [
        path for path in root.glob(f"*{BACKUP_SUFFIX}") if path.is_file() and not path.is_symlink()
    ]
    candidates.sort(key=lambda path: (path.stat().st_mtime_ns, path.name), reverse=True)
    for old_path in candidates[keep_count:]:
        try:
            old_path.unlink()
        except OSError:
            LOGGER.warning("backup.retention.delete_failed reason_code=filesystem_error")


def create_backup(*, apply_retention: bool = True) -> BackupResult:
    """Dump PostgreSQL and private documents into a single AES-GCM encrypted archive."""
    # Fail before touching PostgreSQL or copying patient documents if key
    # provisioning is missing or malformed.
    try:
        _configured_master_key()
        root = _private_directory(Path(settings.BACKUP_STORAGE_ROOT))
        documents_root = assert_storage_outside_application(
            settings.DOCUMENT_STORAGE_ROOT,
            settings.BASE_DIR,
        )
        if (
            root == documents_root
            or root in documents_root.parents
            or documents_root in root.parents
        ):
            raise BackupOperationError("backup_and_document_roots_overlap")
        installation = Installation.objects.get()
    except Installation.DoesNotExist, Installation.MultipleObjectsReturned:
        LOGGER.error("backup.failed reason_code=installation_identity_unavailable")
        raise BackupOperationError("installation_identity_unavailable") from None
    except BackupOperationError as exc:
        LOGGER.error("backup.failed reason_code=%s", exc.reason_code)
        raise
    except Exception:
        LOGGER.error("backup.failed reason_code=backup_preflight_failed")
        raise BackupOperationError("backup_preflight_failed") from None

    created = datetime.now(UTC)
    created_text = created.isoformat(timespec="seconds").replace("+00:00", "Z")
    timestamp = created.strftime("%Y%m%dT%H%M%SZ")
    filename = f"dr-saadat-{timestamp}-{uuid.uuid4().hex[:10]}{BACKUP_SUFFIX}"
    final_path = root / filename
    temporary_encrypted = root / f".{filename}.partial"

    try:
        with tempfile.TemporaryDirectory(prefix=".backup-work-", dir=root) as work:
            work_root = Path(work)
            database_dump = work_root / "database.dump"
            document_snapshot = work_root / "documents"
            payload_path = work_root / "payload.tar.gz"

            _dump_database(database_dump)
            document_records = _copy_document_snapshot(documents_root, document_snapshot)
            _validate_document_catalogue(document_records)
            database_hash, database_size = _sha256_file(database_dump)
            manifest: dict[str, Any] = {
                "format_version": FORMAT_VERSION,
                "product": "dr-saadat",
                "created_at": created_text,
                "installation_id": str(installation.installation_id),
                "database_dump": {
                    "path": "database.dump",
                    "size_bytes": database_size,
                    "sha256": database_hash,
                    "format": "postgresql-custom",
                },
                "documents": document_records,
                "document_count": len(document_records),
            }
            _make_payload_archive(
                archive_path=payload_path,
                database_dump=database_dump,
                document_snapshot=document_snapshot,
                manifest=manifest,
            )
            encrypted_hash, encrypted_size = _encrypt_file(payload_path, temporary_encrypted)
            os.replace(temporary_encrypted, final_path)
            try:
                final_path.chmod(0o600)
            except OSError:
                if os.name != "nt":
                    raise BackupOperationError("backup_permissions_failed") from None
            # Authenticate the newly written archive before pruning any previous copies.
            # A failed verification must not delete known older recovery points.
            try:
                verified = verify_backup(final_path)
                if verified["installation_id"] != str(installation.installation_id):
                    raise BackupIntegrityError("backup_installation_mismatch")
            except BackupOperationError:
                final_path.unlink(missing_ok=True)
                raise
            if apply_retention:
                _apply_retention(root, int(settings.BACKUP_RETENTION_COUNT))
            LOGGER.info(
                "backup.created file=%s size_bytes=%s document_count=%s",
                filename,
                encrypted_size,
                len(document_records),
            )
            return BackupResult(
                path=final_path,
                size_bytes=encrypted_size,
                sha256=encrypted_hash,
                document_count=len(document_records),
                installation_id=str(installation.installation_id),
                created_at=created_text,
            )
    except BackupOperationError as exc:
        temporary_encrypted.unlink(missing_ok=True)
        LOGGER.error("backup.failed reason_code=%s", exc.reason_code)
        raise
    except Exception:
        temporary_encrypted.unlink(missing_ok=True)
        LOGGER.error("backup.failed reason_code=backup_unexpected_failure")
        raise BackupOperationError("backup_unexpected_failure") from None


def verify_backup(path: str | Path) -> dict[str, Any]:
    """Authenticate and inspect a portable backup without extracting its contents."""
    candidate = Path(path).expanduser()
    if candidate.is_symlink():
        raise BackupIntegrityError("backup_path_symlink_rejected")
    try:
        candidate = candidate.resolve(strict=True)
    except OSError:
        raise BackupIntegrityError("backup_file_not_found") from None
    if not candidate.is_file() or candidate.suffix.lower() != BACKUP_SUFFIX:
        raise BackupIntegrityError("backup_file_not_found")

    try:
        root = _private_directory(Path(settings.BACKUP_STORAGE_ROOT))
        with tempfile.TemporaryDirectory(prefix=".backup-verify-", dir=root) as work:
            payload = Path(work) / "payload.tar.gz"
            _decrypt_file(candidate, payload)
            manifest = _verify_payload_archive(payload)
    except BackupOperationError:
        raise
    except Exception:
        raise BackupIntegrityError("backup_verification_failed") from None
    LOGGER.info(
        "backup.verified file=%s installation_id=%s",
        candidate.name,
        manifest["installation_id"],
    )
    return manifest
