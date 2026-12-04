"""Private document storage and upload validation."""

from __future__ import annotations

import hashlib
import socket
import struct
import unicodedata
import uuid
from pathlib import Path
from typing import BinaryIO

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.text import get_valid_filename

from dr_saadat.apps.documents.models import PatientDocument

ALLOWED_TYPES = {
    ".pdf": ("application/pdf",),
    ".jpg": ("image/jpeg",),
    ".jpeg": ("image/jpeg",),
    ".png": ("image/png",),
    ".webp": ("image/webp",),
}


class InvalidDocument(Exception):
    """The uploaded content does not satisfy the document policy."""


class InfectedDocument(InvalidDocument):
    """The configured antivirus scanner reported malware."""


class DocumentScannerUnavailable(Exception):
    """A required antivirus scanner could not be reached or used."""


def document_storage() -> FileSystemStorage:
    """Return private filesystem storage rooted outside the application directory."""
    return FileSystemStorage(
        location=settings.DOCUMENT_STORAGE_ROOT,
        base_url=None,
        file_permissions_mode=0o600,
        directory_permissions_mode=0o700,
    )


def sanitize_original_filename(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value or "")
    leaf = normalized.replace("\\", "/").split("/")[-1].strip()
    leaf = "".join(character for character in leaf if character.isprintable())
    leaf = get_valid_filename(leaf).strip(" .")
    if not leaf or leaf in {".", ".."}:
        raise InvalidDocument("A valid file name is required.")
    suffix = Path(leaf).suffix.lower()
    if suffix not in ALLOWED_TYPES:
        raise InvalidDocument("This file extension is not allowed.")
    if len(leaf) > 255:
        stem = Path(leaf).stem[: 255 - len(suffix)]
        leaf = f"{stem}{suffix}"
    return leaf


def _signature_mime(prefix: bytes) -> str | None:
    if prefix.startswith(b"%PDF-"):
        return "application/pdf"
    if prefix.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if prefix.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(prefix) >= 12 and prefix[:4] == b"RIFF" and prefix[8:12] == b"WEBP":
        return "image/webp"
    return None


def inspect_upload(uploaded_file: BinaryIO, original_name: str) -> tuple[str, str, int, str]:
    """Validate extension and magic bytes while hashing the complete upload."""
    safe_name = sanitize_original_filename(original_name)
    extension = Path(safe_name).suffix.lower()
    digest = hashlib.sha256()
    prefix = b""
    total = 0

    uploaded_file.seek(0)
    for chunk in uploaded_file.chunks():  # type: ignore[attr-defined]
        if not prefix:
            prefix = chunk[:32]
        total += len(chunk)
        if total > settings.DOCUMENT_MAX_UPLOAD_BYTES:
            raise InvalidDocument("The file exceeds the configured upload size limit.")
        digest.update(chunk)

    if total == 0:
        raise InvalidDocument("Empty files are not allowed.")

    detected = _signature_mime(prefix)
    expected = ALLOWED_TYPES[extension][0]
    if detected != expected:
        raise InvalidDocument("The file content does not match its allowed extension.")

    uploaded_file.seek(0)
    return safe_name, detected, total, digest.hexdigest()


def scan_upload(uploaded_file: BinaryIO) -> str:
    """Scan with ClamAV INSTREAM when required; fail closed if production scanning is required."""
    if not settings.DOCUMENT_ANTIVIRUS_REQUIRED:
        uploaded_file.seek(0)
        return PatientDocument.ScanStatus.NOT_SCANNED

    host = settings.CLAMD_HOST
    port = settings.CLAMD_PORT
    timeout = settings.CLAMD_TIMEOUT_SECONDS
    try:
        with socket.create_connection((host, port), timeout=timeout) as connection:
            connection.settimeout(timeout)
            connection.sendall(b"zINSTREAM\0")
            uploaded_file.seek(0)
            for chunk in uploaded_file.chunks():  # type: ignore[attr-defined]
                connection.sendall(struct.pack("!I", len(chunk)))
                connection.sendall(chunk)
            connection.sendall(struct.pack("!I", 0))
            response = bytearray()
            while True:
                block = connection.recv(4096)
                if not block:
                    break
                response.extend(block)
                if b"\0" in block:
                    break
    except OSError as exc:
        raise DocumentScannerUnavailable("The required antivirus scanner is unavailable.") from exc
    finally:
        uploaded_file.seek(0)

    result = bytes(response).decode("utf-8", errors="replace").strip("\0")
    if result.endswith("OK"):
        return PatientDocument.ScanStatus.CLEAN
    if "FOUND" in result:
        raise InfectedDocument("The uploaded file was rejected by the antivirus scanner.")
    raise DocumentScannerUnavailable("The antivirus scanner returned an invalid response.")


def build_storage_key(patient_id: uuid.UUID, filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    return f"patients/{patient_id}/{uuid.uuid4().hex}{suffix}"


def assert_storage_outside_application(root: str | Path, base_dir: str | Path) -> Path:
    resolved_root = Path(root).expanduser().resolve()
    resolved_base = Path(base_dir).resolve()
    if (
        resolved_root == resolved_base
        or resolved_base in resolved_root.parents
        or resolved_root in resolved_base.parents
    ):
        raise ValueError("Document storage must be outside the application directory.")
    return resolved_root
