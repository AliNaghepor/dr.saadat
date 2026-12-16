from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APIClient

from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.documents.models import PatientDocument
from dr_saadat.apps.documents.storage import InfectedDocument
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.treatments.models import TreatmentSession

User = get_user_model()
PDF_BYTES = b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"


@pytest.fixture
def private_document_storage(tmp_path: Path) -> Iterator[Path]:
    root = tmp_path / "private-documents"
    with override_settings(
        DOCUMENT_STORAGE_ROOT=root,
        DOCUMENT_ANTIVIRUS_REQUIRED=False,
        DOCUMENT_MAX_UPLOAD_BYTES=10 * 1024 * 1024,
    ):
        yield root


def _superuser(username: str = "documents-admin") -> Any:
    return User.objects.create_superuser(
        username=username,
        password="Strong-test-password-123",
    )


def _patient(actor: Any, number: int = 1) -> Patient:
    return Patient.objects.create(
        file_number=f"{number:08d}",
        alternate_identifier=f"DOC-ALT-{number}",
        first_name="Test",
        last_name="Patient",
        created_by=actor,
        updated_by=actor,
    )


def _client(user: Any) -> APIClient:
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _upload(filename: str = "consent.pdf", content: bytes = PDF_BYTES) -> SimpleUploadedFile:
    return SimpleUploadedFile(filename, content, content_type="application/pdf")


def _url(patient: Patient) -> str:
    return f"/api/v1/patients/{patient.pk}/documents/"


def _user_with_permissions(*codes: str) -> Any:
    user = User.objects.create_user(
        username=f"document-user-{User.objects.count()}",
        password="Strong-test-password-123",
    )
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(
        code=f"document_test_role_{User.objects.count()}",
        name="Document test role",
    )
    role.permissions.set(PermissionCode.objects.filter(code__in=codes))
    profile.roles.add(role)
    return user


@pytest.mark.django_db
def test_upload_list_and_download_are_private_and_audited(private_document_storage: Path) -> None:
    user = _superuser()
    patient = _patient(user)
    client = _client(user)

    uploaded = client.post(
        _url(patient),
        {"file": _upload(), "source_type": "patient", "category": "consent"},
        format="multipart",
    )

    assert uploaded.status_code == 201
    document = PatientDocument.objects.get(pk=uploaded.data["id"])
    tracking_code = uploaded.data["tracking_code"]
    assert tracking_code == "DOC-1"
    assert AuditEvent.objects.get(tracking_code=tracking_code).object_id == str(document.pk)
    physical = client.patch(
        f"/api/v1/patients/{patient.pk}/",
        {"physical_cbct_received": True},
        format="json",
        HTTP_X_DR_PATIENT_VERSION=patient.updated_at.isoformat(),
    )
    assert physical.status_code == 200
    assert physical.data["tracking_code"] == "DOC-2"
    assert Patient.objects.get(pk=patient.pk).physical_cbct_received
    for reference in (tracking_code, physical.data["tracking_code"]):
        change = client.get(f"/api/v1/patients/{patient.pk}/changes/{reference}/")
        assert change.status_code == 200
        assert change.data["section"] == "documents"
    assert document.patient_id == patient.pk
    assert document.original_filename == "consent.pdf"
    assert document.content_type == "application/pdf"
    assert document.scan_status == PatientDocument.ScanStatus.NOT_SCANNED
    assert document.sha256
    assert "consent.pdf" not in document.storage_key
    stored_path = private_document_storage / document.storage_key
    assert stored_path.is_file()
    assert settings.BASE_DIR not in stored_path.resolve().parents

    listed = client.get(_url(patient))
    assert listed.status_code == 200
    assert [row["id"] for row in listed.data["results"]] == [str(document.pk)]

    downloaded = client.get(f"{_url(patient)}{document.pk}/download/")
    assert downloaded.status_code == 200
    response_with_stream = cast(Any, downloaded)
    streaming_content = cast(Iterator[bytes], response_with_stream.streaming_content)
    assert b"".join(streaming_content) == PDF_BYTES
    assert downloaded["X-Content-Type-Options"] == "nosniff"
    assert "attachment" in downloaded["Content-Disposition"]


@pytest.mark.django_db
def test_upload_rejects_source_that_belongs_to_another_patient(
    private_document_storage: Path,
) -> None:
    user = _superuser("documents-source-admin")
    patient = _patient(user, 1)
    other_patient = _patient(user, 2)
    session = TreatmentSession.objects.create(
        session_number="DCS00000001",
        patient_id=other_patient.pk,
        created_by=user,
        updated_by=user,
    )

    response = _client(user).post(
        _url(patient),
        {
            "file": _upload(),
            "source_type": "treatment_session",
            "source_id": str(session.pk),
        },
        format="multipart",
    )

    assert response.status_code == 400
    assert PatientDocument.objects.count() == 0
    assert not private_document_storage.exists()


@pytest.mark.django_db
def test_patient_source_rejects_unexpected_source_id(private_document_storage: Path) -> None:
    user = _superuser("documents-source-id-admin")
    patient = _patient(user)

    response = _client(user).post(
        _url(patient),
        {
            "file": _upload(),
            "source_type": "patient",
            "source_id": str(uuid4()),
        },
        format="multipart",
    )

    assert response.status_code == 400
    assert PatientDocument.objects.count() == 0


@pytest.mark.django_db
def test_upload_requires_document_create_and_patient_read_permissions(
    private_document_storage: Path,
) -> None:
    user = _user_with_permissions("patients.read")
    patient = _patient(_superuser("documents-permission-patient-admin"))

    response = _client(user).post(
        _url(patient),
        {"file": _upload(), "source_type": "patient"},
        format="multipart",
    )

    assert response.status_code == 403
    assert PatientDocument.objects.count() == 0


@pytest.mark.django_db
def test_listing_and_download_enforce_source_specific_read_permissions(
    private_document_storage: Path,
) -> None:
    admin = _superuser("documents-source-access-admin")
    patient = _patient(admin)
    session = TreatmentSession.objects.create(
        session_number="DCS00000002",
        patient_id=patient.pk,
        created_by=admin,
        updated_by=admin,
    )
    upload_response = _client(admin).post(
        _url(patient),
        {
            "file": _upload(),
            "source_type": "treatment_session",
            "source_id": str(session.pk),
        },
        format="multipart",
    )
    assert upload_response.status_code == 201

    reader = _user_with_permissions("patients.read", "documents.read", "documents.download")
    reader_client = _client(reader)
    listed = reader_client.get(_url(patient))
    assert listed.status_code == 200
    assert listed.data["results"] == []

    downloaded = reader_client.get(f"{_url(patient)}{upload_response.data['id']}/download/")
    assert downloaded.status_code == 403


@pytest.mark.django_db
def test_user_cannot_download_another_patient_document(private_document_storage: Path) -> None:
    admin = _superuser("documents-patient-boundary-admin")
    owner = _patient(admin, 1)
    other = _patient(admin, 2)
    uploaded = _client(admin).post(
        _url(owner),
        {"file": _upload(), "source_type": "patient"},
        format="multipart",
    )
    document_id = uploaded.data["id"]

    response = _client(admin).get(f"{_url(other)}{document_id}/download/")

    assert response.status_code == 404


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("filename", "content"),
    [
        ("payload.exe", b"MZ" + b"x" * 64),
        ("fake.pdf", b"<html><script>alert(1)</script></html>"),
        ("image.png", b"%PDF-1.7\nnot-a-png"),
    ],
)
def test_upload_rejects_unsupported_or_mismatched_file_content(
    private_document_storage: Path,
    filename: str,
    content: bytes,
) -> None:
    user = _superuser(f"documents-invalid-{filename.replace('.', '-')}")
    patient = _patient(user)

    response = _client(user).post(
        _url(patient),
        {"file": _upload(filename, content), "source_type": "patient"},
        format="multipart",
    )

    assert response.status_code == 400
    assert PatientDocument.objects.count() == 0
    assert not private_document_storage.exists()


@pytest.mark.django_db
def test_upload_rejects_empty_and_oversized_files(private_document_storage: Path) -> None:
    user = _superuser("documents-size-admin")
    patient = _patient(user)

    empty = _client(user).post(
        _url(patient),
        {"file": _upload("empty.pdf", b""), "source_type": "patient"},
        format="multipart",
    )
    assert empty.status_code == 400

    with override_settings(DOCUMENT_MAX_UPLOAD_BYTES=16):
        oversized = _client(user).post(
            _url(patient),
            {"file": _upload("large.pdf", PDF_BYTES), "source_type": "patient"},
            format="multipart",
        )

    assert oversized.status_code == 400
    assert PatientDocument.objects.count() == 0


@pytest.mark.django_db
def test_required_antivirus_outage_fails_closed(private_document_storage: Path) -> None:
    user = _superuser("documents-av-outage-admin")
    patient = _patient(user)

    with override_settings(DOCUMENT_ANTIVIRUS_REQUIRED=True):
        with patch(
            "dr_saadat.apps.documents.storage.socket.create_connection",
            side_effect=OSError("scanner unavailable"),
        ):
            response = _client(user).post(
                _url(patient),
                {"file": _upload(), "source_type": "patient"},
                format="multipart",
            )

    assert response.status_code == 503
    assert PatientDocument.objects.count() == 0
    assert not private_document_storage.exists()


@pytest.mark.django_db
def test_antivirus_rejection_does_not_store_file(private_document_storage: Path) -> None:
    user = _superuser("documents-infected-admin")
    patient = _patient(user)

    with override_settings(DOCUMENT_ANTIVIRUS_REQUIRED=True):
        with patch(
            "dr_saadat.apps.documents.application.uploads.scan_upload",
            side_effect=InfectedDocument("malware found"),
        ):
            response = _client(user).post(
                _url(patient),
                {"file": _upload(), "source_type": "patient"},
                format="multipart",
            )

    assert response.status_code == 400
    assert PatientDocument.objects.count() == 0
    assert not private_document_storage.exists()


@pytest.mark.django_db
def test_metadata_read_permission_does_not_grant_file_download(
    private_document_storage: Path,
) -> None:
    admin = _superuser("documents-download-grant-admin")
    patient = _patient(admin)
    uploaded = _client(admin).post(
        _url(patient),
        {"file": _upload(), "source_type": "patient"},
        format="multipart",
    )
    assert uploaded.status_code == 201

    metadata_reader = _user_with_permissions("patients.read", "documents.read")
    reader_client = _client(metadata_reader)
    listed = reader_client.get(_url(patient))
    assert listed.status_code == 200
    assert len(listed.data["results"]) == 1

    downloaded = reader_client.get(f"{_url(patient)}{uploaded.data['id']}/download/")
    assert downloaded.status_code == 403
