"""Document upload orchestration and source ownership validation."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from django.db import transaction

from dr_saadat.apps.appointments.models import Appointment
from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.documents.models import PatientDocument
from dr_saadat.apps.documents.storage import (
    build_storage_key,
    document_storage,
    inspect_upload,
    scan_upload,
)
from dr_saadat.apps.insurance.models import InsuranceReferral
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.treatments.models import TreatmentSession


class InvalidDocumentSource(Exception):
    """The requested source does not belong to the supplied patient."""


def validate_source(*, patient: Patient, source_type: str, source_id: UUID | None) -> None:
    if source_type == PatientDocument.SourceType.PATIENT:
        if source_id is not None:
            raise InvalidDocumentSource("Patient-owned documents must not include a source ID.")
        return

    if source_id is None:
        raise InvalidDocumentSource("A source ID is required for this document type.")

    if source_type == PatientDocument.SourceType.TREATMENT_SESSION:
        exists = TreatmentSession.objects.filter(pk=source_id, patient_id=patient.pk).exists()
    elif source_type == PatientDocument.SourceType.APPOINTMENT:
        exists = Appointment.objects.filter(pk=source_id, patient_id=patient.pk).exists()
    elif source_type == PatientDocument.SourceType.INSURANCE_REFERRAL:
        exists = InsuranceReferral.objects.filter(pk=source_id, patient_id=patient.pk).exists()
    else:
        exists = False

    if not exists:
        raise InvalidDocumentSource("The selected source does not belong to this patient.")


def create_patient_document(
    *,
    patient: Patient,
    actor: Any,
    uploaded_file: Any,
    category: str,
    source_type: str,
    source_id: UUID | None,
    request: Any = None,
) -> tuple[PatientDocument, AuditEvent]:
    validate_source(patient=patient, source_type=source_type, source_id=source_id)
    original_name, content_type, size_bytes, digest = inspect_upload(
        uploaded_file, uploaded_file.name
    )
    scan_status = scan_upload(uploaded_file)
    storage = document_storage()
    storage_key = build_storage_key(patient.pk, original_name)
    saved_key = storage.save(storage_key, uploaded_file)

    try:
        with transaction.atomic():
            document = PatientDocument.objects.create(
                patient=patient,
                source_type=source_type,
                source_id=source_id,
                category=category,
                original_filename=original_name,
                storage_key=saved_key,
                content_type=content_type,
                size_bytes=size_bytes,
                sha256=digest,
                scan_status=scan_status,
                uploaded_by=actor,
            )
            event = record_event(
                tracking_prefix="DOC",
                actor=actor,
                action="documents.patient_document.uploaded",
                module="documents",
                object_type="patient_document",
                object_id=str(document.pk),
                after_data={
                    "patient_id": str(patient.pk),
                    "source_type": source_type,
                    "category": category,
                    "size_bytes": size_bytes,
                    "sha256": digest,
                    "scan_status": scan_status,
                },
                request=request,
            )
    except Exception:
        storage.delete(saved_key)
        raise

    return document, event
