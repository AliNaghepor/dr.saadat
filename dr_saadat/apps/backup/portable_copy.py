"""Copy an encrypted archive to approved separate storage without exposing plaintext."""

import os
import shutil
import stat
import tempfile
from pathlib import Path
from uuid import UUID

from django.conf import settings

from dr_saadat.apps.backup.services import (
    BACKUP_SUFFIX,
    BackupOperationError,
    _sha256_file,
    verify_backup,
)


def export_verified_backup(
    source: Path, destination: Path, *, installation_id: UUID
) -> tuple[str, int]:
    """Verify the exact staged ciphertext and publish only to a new filename.

    Destination selection is an authorized Host maintenance operation, never an
    API parameter. A separate path is required; the operator must also ensure
    that the destination is on independent protected physical storage.
    """
    source = Path(source)
    destination = Path(destination)
    if source.is_symlink() or not source.is_file() or source.suffix.lower() != BACKUP_SUFFIX:
        raise BackupOperationError("backup_export_source_invalid")
    if (
        destination.suffix.lower() != BACKUP_SUFFIX
        or destination.exists()
        or destination.is_symlink()
    ):
        raise BackupOperationError("backup_export_destination_invalid")
    root = Path(settings.BACKUP_STORAGE_ROOT).resolve()
    documents = Path(settings.DOCUMENT_STORAGE_ROOT).resolve()
    source = source.resolve(strict=True)
    target = destination.resolve()
    if not source.is_relative_to(root):
        raise BackupOperationError("backup_export_source_outside_host")
    if not target.parent.is_dir() or target.parent.is_symlink():
        raise BackupOperationError("backup_export_destination_invalid")
    for protected in (root, documents, Path(settings.BASE_DIR).resolve()):
        if target.is_relative_to(protected):
            raise BackupOperationError("backup_export_requires_separate_destination")
    temporary = None
    try:
        # Keep the stage on the destination volume. It contains ciphertext only.
        fd, name = tempfile.mkstemp(prefix=".dr-export-", suffix=BACKUP_SUFFIX, dir=target.parent)
        temporary = Path(name)
        with os.fdopen(fd, "wb") as output, source.open("rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode):
                raise BackupOperationError("backup_export_source_invalid")
            shutil.copyfileobj(stream, output)
            output.flush()
            os.fsync(output.fileno())
            after = os.fstat(stream.fileno())
            if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                raise BackupOperationError("backup_export_source_changed")
        manifest = verify_backup(temporary)
        if manifest["installation_id"] != str(installation_id):
            raise BackupOperationError("backup_export_installation_mismatch")
        digest, size = _sha256_file(temporary)
        # Windows rename fails if the destination exists. POSIX link has the
        # same exclusive publication property. No fallback to overwrite.
        if os.name == "nt":
            os.rename(temporary, target)
            temporary = None
        else:
            os.link(temporary, target)
        return digest, size
    except OSError:
        raise BackupOperationError("backup_export_failed") from None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
