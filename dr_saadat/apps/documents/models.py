"""Patient-owned document metadata; binary content lives outside the application tree."""

import uuid

from django.conf import settings
from django.db import models


class PatientDocument(models.Model):
    class SourceType(models.TextChoices):
        PATIENT = "patient", "Patient"
        TREATMENT_SESSION = "treatment_session", "Treatment session"
        APPOINTMENT = "appointment", "Appointment"
        INSURANCE_REFERRAL = "insurance_referral", "Insurance referral"

    class Category(models.TextChoices):
        CLINICAL_PHOTO = "clinical_photo", "Clinical photo"
        RADIOGRAPH = "radiograph", "Radiograph"
        CONSENT = "consent", "Consent"
        TREATMENT_RECORD = "treatment_record", "Treatment record"
        REFERRAL = "referral", "Referral"
        INSURANCE = "insurance", "Insurance"
        OTHER = "other", "Other"

    class ScanStatus(models.TextChoices):
        CLEAN = "clean", "Scanned clean"
        NOT_SCANNED = "not_scanned", "Antivirus not configured"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    patient = models.ForeignKey(
        "patients.Patient",
        on_delete=models.PROTECT,
        related_name="documents",
    )
    source_type = models.CharField(max_length=24, choices=SourceType.choices)
    source_id = models.UUIDField(null=True, blank=True)
    category = models.CharField(max_length=32, choices=Category.choices, default=Category.OTHER)
    original_filename = models.CharField(max_length=255)
    storage_key = models.CharField(max_length=512, unique=True, editable=False)
    content_type = models.CharField(max_length=100)
    size_bytes = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64, editable=False)
    scan_status = models.CharField(max_length=16, choices=ScanStatus.choices)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="uploaded_patient_documents",
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-uploaded_at", "-pk")
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(source_type="patient", source_id__isnull=True)
                    | (
                        ~models.Q(source_type="patient")
                        & models.Q(source_id__isnull=False)
                    )
                ),
                name="documents_source_reference_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(size_bytes__gt=0),
                name="documents_size_positive",
            ),
        ]
        indexes = [
            models.Index(fields=("patient", "-uploaded_at"), name="docs_patient_time_idx"),
            models.Index(fields=("source_type", "source_id"), name="docs_source_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.patient.file_number}: {self.original_filename}"
