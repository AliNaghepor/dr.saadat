"""Portable recovery-key capsule security boundaries."""

import base64
from pathlib import Path
from uuid import uuid4

import pytest

from dr_saadat.apps.backup.recovery_key import (
    CAPSULE_SIZE,
    RecoveryKeyError,
    create_capsule,
    decode_backup_key,
    open_capsule,
    read_capsule,
    write_capsule,
)

PASSPHRASE = "synthetic recovery phrase for tests only"


def test_recovery_capsule_roundtrip_and_randomization() -> None:
    installation = uuid4()
    key = bytes(range(32))
    first = create_capsule(key, installation, PASSPHRASE)
    second = create_capsule(key, installation, PASSPHRASE)
    assert len(first) == CAPSULE_SIZE
    assert first != second
    assert key not in first
    assert open_capsule(first, PASSPHRASE) == (installation, key)
    assert open_capsule(second, PASSPHRASE) == (installation, key)


@pytest.mark.parametrize("offset", [6, 22, 34, 50, CAPSULE_SIZE - 1])
def test_tampered_capsule_rejected(offset: int) -> None:
    raw = bytearray(create_capsule(b"k" * 32, uuid4(), PASSPHRASE))
    raw[offset] ^= 1
    with pytest.raises(RecoveryKeyError, match="recovery_capsule_authentication_failed"):
        open_capsule(bytes(raw), PASSPHRASE)


def test_wrong_passphrase_and_invalid_length_rejected() -> None:
    raw = create_capsule(b"k" * 32, uuid4(), PASSPHRASE)
    with pytest.raises(RecoveryKeyError, match="recovery_capsule_authentication_failed"):
        open_capsule(raw, "different long synthetic passphrase")
    with pytest.raises(RecoveryKeyError, match="recovery_passphrase_length"):
        create_capsule(b"k" * 32, uuid4(), "short")
    for invalid in (raw[:-1], raw + b"x"):
        with pytest.raises(RecoveryKeyError, match="invalid_recovery_capsule_size"):
            open_capsule(invalid, PASSPHRASE)


def test_backup_key_requires_canonical_encoding() -> None:
    key = b"\xff" * 32
    assert decode_backup_key(base64.urlsafe_b64encode(key).decode()) == key
    with pytest.raises(RecoveryKeyError, match="invalid_backup_key"):
        decode_backup_key(base64.b64encode(key).decode())


def test_capsule_file_never_overwrites_existing_recovery_copy(tmp_path: Path) -> None:
    path = tmp_path / "recovery.drkey"
    capsule = create_capsule(b"k" * 32, uuid4(), PASSPHRASE)
    write_capsule(path, capsule)
    assert read_capsule(path) == capsule
    with pytest.raises(FileExistsError):
        write_capsule(path, create_capsule(b"x" * 32, uuid4(), PASSPHRASE))
    assert read_capsule(path) == capsule


def test_minimum_eight_character_recovery_passphrase() -> None:
    installation = uuid4()
    capsule = create_capsule(b"k" * 32, installation, "A7!mQ2#z")
    assert open_capsule(capsule, "A7!mQ2#z") == (installation, b"k" * 32)
    with pytest.raises(RecoveryKeyError, match="recovery_passphrase_length"):
        create_capsule(b"k" * 32, installation, "1234567")
