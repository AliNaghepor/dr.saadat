from unittest.mock import MagicMock, patch

import pytest

from dr_saadat.apps.backup.restore_rehearsal import (
    _reconcile,
    _require_empty_cluster,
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
    admin = _admin_with_rows([
        ("postgres", "rehearsal", 6543, 180007),
        (True, False, False, False, False),
        None,
    ])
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
