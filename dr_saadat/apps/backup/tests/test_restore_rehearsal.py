import hashlib
import io
import tarfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from dr_saadat.apps.backup.restore_rehearsal import (
    _document_parts,
    _reconcile,
    _require_empty_cluster,
    _stage_documents,
    _validate_target,
)
from dr_saadat.apps.backup.services import BackupIntegrityError, BackupOperationError


@pytest.mark.parametrize(
    ("port", "role", "reason"),
    [
        (5432, "rehearsal", "rehearsal_requires_separate_postgresql_port"),
        (0, "rehearsal", "rehearsal_requires_separate_postgresql_port"),
        (6543, "postgres", "rehearsal_requires_dedicated_role"),
        (6543, "dr_saadat", "rehearsal_requires_dedicated_role"),
        (6543, "pg_monitor", "rehearsal_requires_dedicated_role"),
        (6543, "bad;role", "rehearsal_role_invalid"),
    ],
)
def test_rehearsal_refuses_unsafe_target(port: int, role: str, reason: str) -> None:
    with patch("dr_saadat.apps.backup.restore_rehearsal.connection") as source:
        source.settings_dict = {"HOST": "127.0.0.1", "PORT": 5432, "USER": "dr_saadat"}
        with pytest.raises(BackupOperationError, match=f"^{reason}$"):
            _validate_target(port, role)
        _validate_target(6543, "rehearsal")


def _admin_with_rows(rows: list) -> MagicMock:
    admin = MagicMock()
    cursor = admin.cursor.return_value.__enter__.return_value
    cursor.fetchone.side_effect = rows
    return admin


@pytest.mark.parametrize(
    ("rows", "reason"),
    [
        ([("postgres", "rehearsal", 5432, 180007)], "rehearsal_target_identity_invalid"),
        (
            [("postgres", "rehearsal", 6543, 180007), (True, True, False, False, False)],
            "rehearsal_target_role_unsafe",
        ),
        (
            [
                ("postgres", "rehearsal", 6543, 180007),
                (True, False, False, False, False),
                ("dr_saadat",),
            ],
            "rehearsal_target_cluster_not_empty",
        ),
    ],
)
def test_rehearsal_rejects_nonempty_or_privileged_cluster(rows: list, reason: str) -> None:
    admin = _admin_with_rows(rows)
    with pytest.raises(BackupOperationError, match=f"^{reason}$"):
        _require_empty_cluster(admin, 6543, "rehearsal")
    admin.execute.assert_not_called()


def test_rehearsal_accepts_empty_cluster() -> None:
    admin = _admin_with_rows(
        [
            ("postgres", "rehearsal", 6543, 180007),
            (True, False, False, False, False),
            None,
        ]
    )
    _require_empty_cluster(admin, 6543, "rehearsal")
    admin.execute.assert_not_called()


def test_rehearsal_matches_restored_document_metadata() -> None:
    manifest = {
        "installation_id": "dd1ca338-a8d1-4ba7-9f1d-63156652456e",
        "documents": [{"path": "patients/file.pdf", "sha256": "a" * 64, "size_bytes": 100}],
    }
    cursor = MagicMock()
    cursor.fetchall.return_value = [(manifest["installation_id"],)]
    cursor.__iter__.return_value = iter([("patients/file.pdf", "a" * 64, 100)])
    cursor.fetchone.side_effect = [(7,), (2,)]
    result = _reconcile(cursor, manifest)
    assert (result.patient_count, result.document_count, result.user_count) == (7, 1, 2)
    assert result.archived_file_count == 1

    cursor = MagicMock()
    cursor.fetchall.return_value = [(manifest["installation_id"],)]
    cursor.__iter__.return_value = iter([("patients/file.pdf", "b" * 64, 100)])
    with pytest.raises(BackupIntegrityError, match="^restored_document_catalogue_mismatch$"):
        _reconcile(cursor, manifest)


def test_rehearsal_rejects_another_installation_identity() -> None:
    cursor = MagicMock()
    cursor.fetchall.return_value = [("other-installation",)]
    with pytest.raises(BackupIntegrityError, match="^restored_installation_identity_mismatch$"):
        _reconcile(cursor, {"installation_id": "expected-installation", "documents": []})


@pytest.mark.parametrize(
    "relative",
    [
        "../outside.pdf",
        "/absolute.pdf",
        "C:/file.pdf",
        "patients\\file.pdf",
        "patients/file.pdf:alternate",
        "patients/CON.pdf",
        "patients/LPT1",
        "patients/file.pdf.",
        "patients/file.pdf ",
        "patients//file.pdf",
        "patients/./file.pdf",
        "patients/NUL.txt",
    ],
)
def test_restore_rejects_unsafe_document_paths(relative: str) -> None:
    with pytest.raises(BackupIntegrityError, match="restore_document_path_unsafe"):
        _document_parts(relative)


@pytest.mark.parametrize(
    "paths",
    [
        ["patients/File.pdf", "patients/file.pdf"],
        ["Patients/a.pdf", "patients/b.pdf"],
        ["patients/a", "patients/a/b"],
        ["patients/a/b", "patients/a"],
        ["patients/a", "patients/a"],
    ],
)
def test_restore_rejects_document_path_collisions_before_writing(
    tmp_path: Path, paths: list[str]
) -> None:
    manifest = {
        "documents": [{"path": path, "sha256": "a" * 64, "size_bytes": 1} for path in paths]
    }
    destination = tmp_path / "restored"
    with pytest.raises(BackupIntegrityError, match="restore_document_path_collision"):
        _stage_documents(tmp_path / "unused.tar.gz", manifest, destination)
    assert not destination.exists()


def test_restore_materializes_only_verified_document_members(tmp_path: Path) -> None:
    payload = tmp_path / "payload.tar.gz"
    contents = b"synthetic dental attachment"
    with tarfile.open(payload, "w:gz") as archive:
        member = tarfile.TarInfo("documents/patients/file.pdf")
        member.size = len(contents)
        archive.addfile(member, io.BytesIO(contents))
    manifest = {
        "documents": [
            {
                "path": "patients/file.pdf",
                "sha256": hashlib.sha256(contents).hexdigest(),
                "size_bytes": len(contents),
            }
        ]
    }
    destination = tmp_path / "restored"
    _stage_documents(payload, manifest, destination)
    assert (destination / "patients" / "file.pdf").read_bytes() == contents
    with pytest.raises(FileExistsError):
        _stage_documents(payload, manifest, destination)
    manifest["documents"][0]["sha256"] = "0" * 64
    with pytest.raises(BackupIntegrityError, match="restore_document_integrity_failed"):
        _stage_documents(payload, manifest, tmp_path / "tampered")
