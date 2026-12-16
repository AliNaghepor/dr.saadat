"""Portable encrypted backup-key escrow, independent of Windows DPAPI.

A capsule contains ONLY the backup encryption key and its source installation
UUID. It is not a license, activation credential, or Host configuration.
"""

import base64
import os
from pathlib import Path
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

MAGIC = b"DRKEY"
VERSION = b"\x01"
PREFIX = MAGIC + VERSION
SALT_SIZE = 16
NONCE_SIZE = 12
ITERATIONS = 600_000
HEADER_SIZE = len(PREFIX) + SALT_SIZE + NONCE_SIZE + 16
CAPSULE_SIZE = HEADER_SIZE + 32 + 16


class RecoveryKeyError(ValueError):
    """Stable non-secret recovery failure."""


def decode_backup_key(value: str) -> bytes:
    try:
        if not isinstance(value, str) or len(value) != 44:
            raise ValueError
        raw = base64.b64decode(value, altchars=b"-_", validate=True)
        if len(raw) != 32 or base64.urlsafe_b64encode(raw).decode("ascii") != value:
            raise ValueError
        return raw
    except (ValueError, TypeError) as exc:
        raise RecoveryKeyError("invalid_backup_key") from exc


def _derive(passphrase: str, salt: bytes) -> bytes:
    if not isinstance(passphrase, str) or not 8 <= len(passphrase) <= 1024:
        raise RecoveryKeyError("recovery_passphrase_length")
    try:
        password = passphrase.encode("utf-8")
    except UnicodeError as exc:
        raise RecoveryKeyError("recovery_passphrase_encoding") from exc
    return PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=ITERATIONS,
    ).derive(password)


def create_capsule(key: bytes, installation_id: UUID, passphrase: str) -> bytes:
    if not isinstance(key, bytes) or len(key) != 32:
        raise RecoveryKeyError("invalid_backup_key")
    if not isinstance(installation_id, UUID) or installation_id.int == 0:
        raise RecoveryKeyError("invalid_installation_identity")
    salt = os.urandom(SALT_SIZE)
    nonce = os.urandom(NONCE_SIZE)
    header = PREFIX + salt + nonce + installation_id.bytes
    encrypted = AESGCM(_derive(passphrase, salt)).encrypt(nonce, key, header)
    return header + encrypted


def open_capsule(capsule: bytes, passphrase: str) -> tuple[UUID, bytes]:
    if not isinstance(capsule, bytes) or len(capsule) != CAPSULE_SIZE:
        raise RecoveryKeyError("invalid_recovery_capsule_size")
    if not capsule.startswith(PREFIX):
        raise RecoveryKeyError("unsupported_recovery_capsule")
    salt_start = len(PREFIX)
    nonce_start = salt_start + SALT_SIZE
    identity_start = nonce_start + NONCE_SIZE
    salt = capsule[salt_start:nonce_start]
    nonce = capsule[nonce_start:identity_start]
    installation_id = UUID(bytes=capsule[identity_start:HEADER_SIZE])
    if installation_id.int == 0:
        raise RecoveryKeyError("invalid_installation_identity")
    try:
        key = AESGCM(_derive(passphrase, salt)).decrypt(
            nonce,
            capsule[HEADER_SIZE:],
            capsule[:HEADER_SIZE],
        )
    except InvalidTag:
        raise RecoveryKeyError("recovery_capsule_authentication_failed") from None
    return installation_id, key


def read_capsule(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise RecoveryKeyError("recovery_capsule_unavailable")
    with path.open("rb") as stream:
        return stream.read(CAPSULE_SIZE + 1)


def write_capsule(path: Path, capsule: bytes) -> None:
    if len(capsule) != CAPSULE_SIZE or not capsule.startswith(PREFIX):
        raise RecoveryKeyError("invalid_recovery_capsule")
    # Exclusive creation; never overwrite an older recovery capsule or key.
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(capsule)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError:
        # A partial output is never accepted by the reader. Do not remove any
        # pre-existing file: the exclusive create is the ownership boundary.
        raise RecoveryKeyError("recovery_capsule_write_failed") from None
