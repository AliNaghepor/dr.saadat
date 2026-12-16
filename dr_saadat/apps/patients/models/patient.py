"""Patient identity and structured medical history records."""

from __future__ import annotations

import uuid
from typing import Any

from django.conf import settings
from django.db import models

from dr_saadat.apps.patients.domain.normalization import normalize_search_document


class PatientNumberSequence(models.Model):
    """Single installation-wide, row-locked file-number counter."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    next_value = models.PositiveBigIntegerField(default=1)

    class Meta:
        verbose_name = "patient number sequence"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(id=1),
                name="patients_sequence_singleton",
            ),
            models.CheckConstraint(
                condition=models.Q(next_value__gte=1),
                name="patients_sequence_next_positive",
            ),
        ]

    def __str__(self) -> str:
        return f"Patient number sequence (next={self.next_value})"


class Patient(models.Model):
    class Gender(models.TextChoices):
        FEMALE = "female", "Female"
        MALE = "male", "Male"
        UNSPECIFIED = "unspecified", "Unspecified"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    file_number = models.CharField(max_length=8, unique=True, editable=False)
    national_id = models.CharField(max_length=10, blank=True, default="")
    alternate_identifier = models.CharField(max_length=64, blank=True, default="")
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    gender = models.CharField(max_length=16, choices=Gender.choices, default=Gender.UNSPECIFIED)
    birth_date = models.DateField(null=True, blank=True)
    birth_date_jalali = models.CharField(max_length=10, blank=True, default="")
    father_name = models.CharField(max_length=100, blank=True)
    address = models.TextField(blank=True)
    landline = models.CharField(max_length=20, blank=True)
    mobile = models.CharField(max_length=20, blank=True)
    occupation = models.CharField(max_length=100, blank=True)
    education = models.CharField(max_length=100, blank=True)
    marital_status = models.CharField(max_length=32, blank=True)
    referral_source = models.CharField(max_length=100, blank=True)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="patients",
    )
    confirmed_absent = models.JSONField(default=list, blank=True)
    has_opg = models.BooleanField(default=False)
    physical_pre_treatment_photo_received = models.BooleanField(default=False)
    physical_post_treatment_photo_received = models.BooleanField(default=False)
    physical_cbct_received = models.BooleanField(default=False)
    search_document = models.TextField(blank=True, editable=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_patients",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="updated_patients",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    primary_doctor_id = models.UUIDField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ("file_number", "pk")
        constraints = [
            models.UniqueConstraint(
                fields=("national_id",),
                condition=~models.Q(national_id=""),
                name="patients_national_id_uniq",
            ),
            models.UniqueConstraint(
                fields=("alternate_identifier",),
                condition=~models.Q(alternate_identifier=""),
                name="patients_alternate_id_uniq",
            ),
            models.CheckConstraint(
                condition=(
                    (models.Q(national_id="") & ~models.Q(alternate_identifier=""))
                    | (~models.Q(national_id="") & models.Q(alternate_identifier=""))
                ),
                name="patients_exactly_one_identity_key",
            ),
        ]
        indexes = [
            models.Index(fields=("last_name", "first_name"), name="patients_name_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.file_number} — {self.first_name} {self.last_name}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.search_document = normalize_search_document(
            self.file_number,
            self.national_id,
            self.alternate_identifier,
            self.first_name,
            self.last_name,
            self.father_name,
            self.mobile,
        )
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = set(update_fields) | {"search_document"}
        super().save(*args, **kwargs)


class PatientOption(models.Model):
    class Category(models.TextChoices):
        OCCUPATION = "occupation", "Occupation"
        EDUCATION = "education", "Education"
        MARITAL_STATUS = "marital_status", "Marital status"
        REFERRAL_SOURCE = "referral_source", "Referral source"

    category = models.CharField(max_length=32, choices=Category.choices)
    value = models.CharField(max_length=100)
    label = models.CharField(max_length=150)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("category", "sort_order", "label", "pk")
        constraints = [
            models.UniqueConstraint(
                fields=("category", "value"),
                name="patients_option_category_value_uniq",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.category}: {self.label}"


class _PatientMedicalRecord(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.PROTECT)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True

    def __str__(self) -> str:
        return f"{self.__class__.__name__} for patient {self.patient_id}"


class PatientAllergy(_PatientMedicalRecord):
    class Severity(models.TextChoices):
        MILD = "mild", "Mild"
        MODERATE = "moderate", "Moderate"
        SEVERE = "severe", "Severe"
        UNKNOWN = "unknown", "Unknown"

    substance = models.CharField(max_length=150)
    reaction = models.CharField(max_length=250, blank=True)
    severity = models.CharField(max_length=16, choices=Severity.choices, default=Severity.UNKNOWN)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ("-created_at", "-pk")

    def __str__(self) -> str:
        return f"{self.patient.file_number}: allergy — {self.substance}"


class PatientCondition(_PatientMedicalRecord):
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    diagnosed_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "-pk")

    def __str__(self) -> str:
        return f"{self.patient.file_number}: condition — {self.name}"


class PatientMedication(_PatientMedicalRecord):
    name = models.CharField(max_length=150)
    dose = models.CharField(max_length=100, blank=True)
    frequency = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ("-created_at", "-pk")

    def __str__(self) -> str:
        return f"{self.patient.file_number}: medication — {self.name}"


class PatientDoctorHistory(models.Model):
    """Effective-dated primary doctor assignments; doctor IDs are workforce-owned UUIDs."""

    patient = models.ForeignKey(
        Patient, on_delete=models.PROTECT, related_name="primary_doctor_history"
    )
    doctor_id = models.UUIDField()
    assigned_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="patient_doctor_changes"
    )

    class Meta:
        ordering = ("-assigned_at", "-pk")
        constraints = [
            models.UniqueConstraint(
                fields=("patient",),
                condition=models.Q(ended_at__isnull=True),
                name="patients_doctor_current_uniq",
            ),
            models.CheckConstraint(
                condition=models.Q(ended_at__isnull=True)
                | models.Q(ended_at__gte=models.F("assigned_at")),
                name="patients_doctor_valid_period",
            ),
        ]
        indexes = [models.Index(fields=("patient", "-assigned_at"), name="patients_doc_hist_idx")]

    def __str__(self) -> str:
        return f"{self.patient_id} — {self.doctor_id} ({self.assigned_at:%Y-%m-%d})"
