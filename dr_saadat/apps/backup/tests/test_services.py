from __future__ import annotations

import base64
import hashlib
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings

from dr_saadat.apps.backup.services import (
    BackupIntegrityError,
    BackupOperationError,
    create_backup,
    verify_backup,
)
from dr_saadat.apps.clinic.models.installation import Installation
from dr_saadat.apps.documents.models import PatientDocument
from dr_saadat.apps.patients.models import Patient

User = get_user_model()
PDF_BYTES = b"%PDF-1.7\nSynthetic clinic attachment\n%%EOF\n"
BACKUP_KEY = base64.urlsafe_b64encode(bytes(range(32))).decode("ascii")


@pytest.fixture
def backup_environment(tmp_path: Path) -> Iterator[tuple[Path, Path]]:
    documents_root = tmp_path / "private-documents"
    backup_root = tmp_path / "encrypted-backups"
    with override_settings(
        BASE_DIR=tmp_path / "application",
        DOCUMENT_STORAGE_ROOT=documents_root,
        BACKUP_STORAGE_ROOT=backup_root,
        BACKUP_ENCRYPTION_KEY=BACKUP_KEY,
        BACKUP_RETENTION_COUNT=2,
        BACKUP_DUMP_TIMEOUT_SECONDS=30,
        BACKUP_PG_DUMP_PATH="pg_dump",
    ):
        yield documents_root, backup_root


def _seed_document(documents_root: Path) -> tuple[PatientDocument, Path]:
    actor = User.objects.create_superuser(
        username="backup-test-owner",
        password="Strong-test-password-123",
    )
    patient = Patient.objects.create(
        file_number="89000001",
        alternate_identifier="BACKUP-TEST-1",
        first_name="Synthetic",
        last_name="Patient",
        created_by=actor,
        updated_by=actor,
    )
    relative_key = f"patients/{patient.pk}/consent.pdf"
    file_path = documents_root / relative_key
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_bytes(PDF_BYTES)
    document = PatientDocument.objects.create(
        patient=patient,
        source_type=PatientDocument.SourceType.PATIENT,
        category=PatientDocument.Category.CONSENT,
        original_filename="consent.pdf",
        storage_key=relative_key,
        content_type="application/pdf",
        size_bytes=len(PDF_BYTES),
        sha256=hashlib.sha256(PDF_BYTES).hexdigest(),
        scan_status=PatientDocument.ScanStatus.NOT_SCANNED,
        uploaded_by=actor,
    )
    return document, file_path


def _fake_pg_dump(destination: Path) -> None:
    destination.write_bytes(b"synthetic PostgreSQL custom-format dump payload")


@pytest.mark.django_db
def test_backup_contains_encrypted_database_and_private_documents_and_verifies(
    backup_environment: tuple[Path, Path],
) -> None:
    documents_root, backup_root = backup_environment
    Installation.objects.create()
    document, stored_document = _seed_document(documents_root)

    with patch("dr_saadat.apps.backup.services._dump_database", side_effect=_fake_pg_dump):
        result = create_backup()

    assert result.path.parent == backup_root
    assert result.path.suffix == ".drsb"
    encrypted = result.path.read_bytes()
    assert encrypted.startswith(b"DRSAADAT")
    assert b"synthetic PostgreSQL custom-format dump payload" not in encrypted
    assert PDF_BYTES not in encrypted
    assert result.sha256 == hashlib.sha256(encrypted).hexdigest()
    assert result.document_count == 1
    assert stored_document.exists()

    manifest = verify_backup(result.path)
    assert manifest["installation_id"] == str(Installation.objects.get().installation_id)
    assert manifest["document_count"] == 1
    assert manifest["documents"] == [
        {
            "path": document.storage_key,
            "size_bytes": len(PDF_BYTES),
            "sha256": hashlib.sha256(PDF_BYTES).hexdigest(),
        }
    ]
    assert manifest["database_dump"]["format"] == "postgresql-custom"


@pytest.mark.django_db
def test_backup_verification_rejects_ciphertext_tampering(
    backup_environment: tuple[Path, Path],
) -> None:
    _, backup_root = backup_environment
    Installation.objects.create()
    with patch("dr_saadat.apps.backup.services._dump_database", side_effect=_fake_pg_dump):
        result = create_backup()

    tampered_path = backup_root / "tampered.drsb"
    payload = bytearray(result.path.read_bytes())
    payload[len(payload) // 2] ^= 0x40
    tampered_path.write_bytes(payload)

    with pytest.raises(BackupIntegrityError, match="backup_authentication_failed"):
        verify_backup(tampered_path)


@pytest.mark.django_db
def test_backup_retention_runs_after_success_and_keeps_configured_count(
    backup_environment: tuple[Path, Path],
) -> None:
    _, backup_root = backup_environment
    Installation.objects.create()
    with patch("dr_saadat.apps.backup.services._dump_database", side_effect=_fake_pg_dump):
        first = create_backup()
        second = create_backup()
        third = create_backup()

    remaining = list(backup_root.glob("*.drsb"))
    assert len(remaining) == 2
    assert third.path in remaining
    assert first.path not in remaining or second.path not in remaining


@pytest.mark.django_db
def test_backup_refuses_to_create_archive_without_separate_encryption_key(
    backup_environment: tuple[Path, Path],
) -> None:
    _, backup_root = backup_environment
    Installation.objects.create()
    with (
        override_settings(BACKUP_ENCRYPTION_KEY=""),
        patch("dr_saadat.apps.backup.services._dump_database", side_effect=_fake_pg_dump),
        pytest.raises(BackupOperationError, match="backup_encryption_key_missing"),
    ):
        create_backup()

    assert list(backup_root.glob("*.drsb")) == []


@pytest.mark.django_db
def test_backup_fails_closed_when_document_record_does_not_match_storage(
    backup_environment: tuple[Path, Path],
) -> None:
    documents_root, backup_root = backup_environment
    Installation.objects.create()
    document, _ = _seed_document(documents_root)
    document.sha256 = "0" * 64
    document.save(update_fields=["sha256"])

    with (
        patch("dr_saadat.apps.backup.services._dump_database", side_effect=_fake_pg_dump),
        pytest.raises(BackupOperationError, match="document_record_file_mismatch"),
    ):
        create_backup()

    assert list(backup_root.glob("*.drsb")) == []


@pytest.mark.django_db(transaction=True)
def test_real_pg_dump_creates_a_restorable_custom_format_database_archive(
    backup_environment: tuple[Path, Path],
) -> None:
    import shutil
    import subprocess
    import tarfile
    import tempfile

    from django.conf import settings
    from django.db import connection

    from dr_saadat.apps.backup import services

    pg_dump = str(settings.BACKUP_PG_DUMP_PATH)
    pg_dump_exists = (
        Path(pg_dump).is_file() if Path(pg_dump).parent != Path(".") else shutil.which(pg_dump)
    )
    if not pg_dump_exists:
        pytest.skip("A PostgreSQL-compatible pg_dump client is not installed.")
    pg_restore = shutil.which("pg_restore")
    if pg_restore is None:
        pytest.skip("The PostgreSQL pg_restore client is not installed.")

    # The backup service must use the active Django connection, which the
    # pytest runner has redirected to the isolated test_ database.
    assert str(connection.settings_dict["NAME"]).startswith("test_")
    Installation.objects.create()

    result = create_backup()
    manifest = verify_backup(result.path)
    assert manifest["database_dump"]["size_bytes"] > 0

    with tempfile.TemporaryDirectory() as work:
        payload = Path(work) / "payload.tar.gz"
        dump = Path(work) / "database.dump"
        services._decrypt_file(result.path, payload)
        with tarfile.open(payload, mode="r:gz") as archive:
            stream = archive.extractfile("database.dump")
            assert stream is not None
            with stream, dump.open("wb") as target:
                target.write(stream.read())

        restored_listing = subprocess.run(
            [pg_restore, "--list", str(dump)],
            check=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        assert restored_listing.returncode == 0


@pytest.mark.django_db
def test_manual_maintenance_backup_preserves_previous_archives(
    backup_environment: tuple[Path, Path],
) -> None:
    _, backup_root = backup_environment
    Installation.objects.create()
    with patch("dr_saadat.apps.backup.services._dump_database", side_effect=_fake_pg_dump):
        results = [create_backup(apply_retention=False) for _ in range(3)]
    assert len(list(backup_root.glob("*.drsb"))) == 3
    for result in results:
        assert result.path.is_file()
        assert verify_backup(result.path)["installation_id"] == str(
            Installation.objects.get().installation_id
        )


@pytest.mark.django_db
def test_failed_new_archive_verification_never_prunes_old_backups(
    backup_environment: tuple[Path, Path],
) -> None:
    _, root = backup_environment
    Installation.objects.create()
    with patch("dr_saadat.apps.backup.services._dump_database", side_effect=_fake_pg_dump):
        existing = [create_backup(apply_retention=False) for _ in range(3)]
        with patch(
            "dr_saadat.apps.backup.services.verify_backup",
            side_effect=BackupIntegrityError("backup_authentication_failed"),
        ):
            with pytest.raises(BackupIntegrityError, match="backup_authentication_failed"):
                create_backup()
    assert set(root.glob("*.drsb")) == {item.path for item in existing}


@pytest.mark.django_db
def test_export_authenticates_exact_ciphertext_and_refuses_overwrite(
    backup_environment: tuple[Path, Path], tmp_path: Path
) -> None:
    from dr_saadat.apps.backup.portable_copy import export_verified_backup

    _, root = backup_environment
    installation = Installation.objects.create()
    with patch("dr_saadat.apps.backup.services._dump_database", side_effect=_fake_pg_dump):
        backup = create_backup()
    separate = tmp_path / "external"
    separate.mkdir()
    target = separate / "copy.drsb"
    identity = installation.installation_id
    assert export_verified_backup(backup.path, target, installation_id=identity) == (
        backup.sha256,
        backup.size_bytes,
    )
    assert target.read_bytes() == backup.path.read_bytes()
    with pytest.raises(BackupOperationError, match="backup_export_destination_invalid"):
        export_verified_backup(backup.path, target, installation_id=identity)
    with pytest.raises(BackupOperationError, match="backup_export_requires_separate_destination"):
        export_verified_backup(backup.path, root / "copy.drsb", installation_id=identity)
    corrupt = root / "bad.drsb"
    corrupt.write_bytes(b"not an encrypted backup")
    invalid = separate / "bad.drsb"
    with pytest.raises(BackupOperationError):
        export_verified_backup(corrupt, invalid, installation_id=identity)
    assert not invalid.exists()
    assert list(separate.iterdir()) == [target]
