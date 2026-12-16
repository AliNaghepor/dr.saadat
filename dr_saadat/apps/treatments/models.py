"""Dental treatment, tooth chart, and immutable clinical history models."""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from dr_saadat.apps.clinic.application.timezone import clinic_localdate
from dr_saadat.apps.insurance.models import (
    InsuranceReferral,
    InsuranceTariffItem,
    Tariff,
    TariffInsuranceServiceMapping,
)


class Tooth(models.Model):
    """Static FDI tooth catalog; FDI remains the canonical stored identifier."""

    class Dentition(models.TextChoices):
        PERMANENT = "permanent", "Permanent"
        DECIDUOUS = "deciduous", "Deciduous"

    class Quadrant(models.TextChoices):
        UPPER_RIGHT = "upper_right", "Upper right"
        UPPER_LEFT = "upper_left", "Upper left"
        LOWER_LEFT = "lower_left", "Lower left"
        LOWER_RIGHT = "lower_right", "Lower right"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    fdi_code = models.CharField(max_length=2, unique=True)
    dentition = models.CharField(max_length=12, choices=Dentition.choices)
    quadrant = models.CharField(max_length=12, choices=Quadrant.choices)
    position = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ("fdi_code",)
        constraints = [
            models.UniqueConstraint(
                fields=("dentition", "quadrant", "position"),
                name="trm_tooth_dentition_quadrant_position_uniq",
            ),
            models.CheckConstraint(
                condition=(
                    Q(dentition="permanent", position__gte=1, position__lte=8)
                    | Q(dentition="deciduous", position__gte=1, position__lte=5)
                ),
                name="trm_tooth_position_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"Tooth {self.fdi_code}"

    @property
    def palmer_code(self) -> str:
        symbols = {
            self.Quadrant.UPPER_RIGHT: "┘",
            self.Quadrant.UPPER_LEFT: "└",
            self.Quadrant.LOWER_LEFT: "┌",
            self.Quadrant.LOWER_RIGHT: "┐",
        }
        position = (
            chr(ord("A") + self.position - 1)
            if self.dentition == self.Dentition.DECIDUOUS
            else str(self.position)
        )
        symbol = symbols[self.Quadrant(self.quadrant)]
        return (
            f"{position}{symbol}"
            if self.quadrant
            in {
                self.Quadrant.UPPER_RIGHT,
                self.Quadrant.LOWER_RIGHT,
            }
            else f"{symbol}{position}"
        )

    @property
    def tooth_name(self) -> str:
        permanent_names = {
            1: "Central incisor",
            2: "Lateral incisor",
            3: "Canine",
            4: "First premolar",
            5: "Second premolar",
            6: "First molar",
            7: "Second molar",
            8: "Third molar",
        }
        deciduous_names = {
            1: "Central incisor",
            2: "Lateral incisor",
            3: "Canine",
            4: "First molar",
            5: "Second molar",
        }
        names = permanent_names if self.dentition == self.Dentition.PERMANENT else deciduous_names
        return f"{self.quadrant.replace('_', ' ').title()} {names[self.position]}"


class TreatmentSessionSequence(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    next_number = models.PositiveBigIntegerField(default=1)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(id=1), name="trm_session_sequence_singleton"),
            models.CheckConstraint(
                condition=Q(next_number__gte=1), name="trm_session_sequence_positive"
            ),
        ]

    def __str__(self) -> str:
        return f"Treatment session sequence ({self.next_number})"


class TreatmentSession(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session_number = models.CharField(max_length=12, unique=True)
    patient_id = models.UUIDField(db_index=True)
    appointment_id = models.UUIDField(null=True, blank=True, db_index=True)
    session_date = models.DateField(default=clinic_localdate, db_index=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN)
    note = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_treatment_sessions",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="updated_treatment_sessions",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-session_date", "-created_at")
        indexes = [
            models.Index(
                fields=("patient_id", "-session_date"), name="trm_session_patient_date_idx"
            ),
            models.Index(fields=("status", "-session_date"), name="trm_session_status_date_idx"),
        ]

    def __str__(self) -> str:
        return self.session_number


class TreatmentSessionHistory(models.Model):
    class ChangeType(models.TextChoices):
        CREATED = "created", "Created"
        UPDATED = "updated", "Updated"
        STATUS = "status", "Status changed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(TreatmentSession, on_delete=models.PROTECT, related_name="history")
    change_type = models.CharField(max_length=12, choices=ChangeType.choices)
    before_data = models.JSONField(null=True, blank=True)
    after_data = models.JSONField(default=dict)
    note = models.CharField(max_length=250, blank=True, default="")
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="treatment_session_history",
    )
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("changed_at", "id")
        indexes = [models.Index(fields=("session", "changed_at"), name="trm_sess_hist_time_idx")]

    def __str__(self) -> str:
        return f"{self.session.session_number}: {self.change_type}"


class TreatmentItem(models.Model):
    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETED = "completed", "Completed"
        NEEDS_CORRECTION = "needs_correction", "Needs correction"
        STOPPED = "stopped", "Stopped"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(TreatmentSession, on_delete=models.PROTECT, related_name="items")
    # Legacy UUID is retained for historical records; new writes use the protected FK.
    tariff_id = models.UUIDField(null=True, blank=True, db_index=True)
    tariff_reference = models.ForeignKey(
        Tariff, null=True, blank=True, on_delete=models.PROTECT, related_name="treatment_items"
    )
    tariff_snapshot = models.JSONField(default=dict, blank=True)
    treatment_name_snapshot = models.CharField(max_length=250)
    treatment_code_snapshot = models.CharField(max_length=64, blank=True, default="")
    treatment_price_snapshot = models.DecimalField(max_digits=14, decimal_places=2)
    # Legacy UUID and snapshot remain readable for pre-INS-04 treatment history.
    insurance_alternative_id = models.UUIDField(null=True, blank=True, db_index=True)
    insurance_alternative_snapshot = models.JSONField(default=dict, blank=True)
    # Retained for historical records; new Mode C writes use insurer tariff items.
    insurance_alternative_mapping = models.ForeignKey(
        TariffInsuranceServiceMapping,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="treatment_items",
    )
    insurance_alternative_tariff_snapshot = models.JSONField(default=dict, blank=True)
    insurance_alternative_tariff_item = models.ForeignKey(
        InsuranceTariffItem,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="treatment_items",
    )
    insurance_letter_id = models.UUIDField(null=True, blank=True, db_index=True)
    insurance_referral = models.ForeignKey(
        InsuranceReferral,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="treatment_items",
    )
    insurance_letter_snapshot = models.JSONField(default=dict, blank=True)
    insurance_only = models.BooleanField(default=False)
    hidden_from_reception = models.BooleanField(default=False)
    insurance_only_waiver_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    doctor_id = models.UUIDField(db_index=True)
    assistant_user_id = models.PositiveBigIntegerField(null=True, blank=True, db_index=True)
    discount_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    discount_reason = models.CharField(max_length=250, blank=True, default="")
    insurance_share = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    patient_share = models.DecimalField(max_digits=14, decimal_places=2)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PLANNED)
    note = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_treatment_items",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="updated_treatment_items",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("created_at", "id")
        constraints = [
            models.CheckConstraint(
                condition=Q(treatment_price_snapshot__gte=0),
                name="trm_item_price_nonnegative",
            ),
            models.CheckConstraint(
                condition=(
                    Q(discount_amount__gte=0)
                    & Q(discount_amount__lte=F("treatment_price_snapshot"))
                ),
                name="trm_item_discount_within_price",
            ),
            models.CheckConstraint(
                condition=Q(discount_amount=0) | ~Q(discount_reason=""),
                name="trm_item_discount_reason_required",
            ),
            models.CheckConstraint(
                condition=(
                    Q(insurance_share__gte=0)
                    & Q(patient_share__gte=0)
                    & Q(insurance_only_waiver_amount__gte=0)
                    & Q(
                        insurance_share=F("treatment_price_snapshot")
                        - F("discount_amount")
                        - F("patient_share")
                        - F("insurance_only_waiver_amount")
                    )
                ),
                name="trm_item_shares_within_net_price",
            ),
            models.CheckConstraint(
                condition=Q(
                    insurance_only=True,
                    patient_share=0,
                    insurance_referral__isnull=False,
                )
                | Q(insurance_only=False, insurance_only_waiver_amount=0),
                name="trm_item_ins_only_allocation",
            ),
        ]
        indexes = [
            models.Index(fields=("session", "status"), name="trm_item_session_status_idx"),
            models.Index(fields=("doctor_id", "created_at"), name="trm_item_doctor_created_idx"),
        ]

    def __str__(self) -> str:
        return self.treatment_name_snapshot

    @property
    def primary_insurer_tariff_item_id(self) -> str | None:
        if (
            isinstance(self.tariff_snapshot, dict)
            and self.tariff_snapshot.get("source") == "insurer_catalogue"
        ):
            return self.tariff_snapshot.get("id")
        return None

    @property
    def is_manual(self) -> bool:
        return (
            self.tariff_reference_id is None
            and self.tariff_id is None
            and self.primary_insurer_tariff_item_id is None
        )


class TreatmentItemTooth(models.Model):
    class Surface(models.TextChoices):
        MESIAL = "M", "Mesial"
        DISTAL = "D", "Distal"
        OCCLUSAL = "O", "Occlusal"
        BUCCAL = "B", "Buccal"
        LINGUAL = "L", "Lingual"
        PALATAL = "P", "Palatal"
        INCISAL = "I", "Incisal"
        FACIAL = "F", "Facial"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    treatment_item = models.ForeignKey(
        TreatmentItem, on_delete=models.PROTECT, related_name="tooth_links"
    )
    tooth = models.ForeignKey(Tooth, on_delete=models.PROTECT, related_name="treatment_links")
    surface_code = models.CharField(max_length=1, choices=Surface.choices, blank=True, default="")
    note = models.CharField(max_length=250, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_treatment_tooth_links",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("tooth__fdi_code", "surface_code")
        constraints = [
            models.UniqueConstraint(
                fields=("treatment_item", "tooth", "surface_code"),
                name="trm_item_tooth_surface_uniq",
            )
        ]

    def __str__(self) -> str:
        return f"{self.tooth.fdi_code} {self.surface_code}".strip()


class TreatmentItemHistory(models.Model):
    class ChangeType(models.TextChoices):
        CREATED = "created", "Created"
        UPDATED = "updated", "Updated"
        STATUS = "status", "Status changed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    treatment_item = models.ForeignKey(
        TreatmentItem, on_delete=models.PROTECT, related_name="history"
    )
    change_type = models.CharField(max_length=12, choices=ChangeType.choices)
    before_data = models.JSONField(null=True, blank=True)
    after_data = models.JSONField(default=dict)
    note = models.CharField(max_length=250, blank=True, default="")
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="treatment_item_history",
    )
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("changed_at", "id")
        indexes = [
            models.Index(fields=("treatment_item", "changed_at"), name="trm_item_hist_time_idx")
        ]

    def __str__(self) -> str:
        return f"{self.treatment_item_id}: {self.change_type}"


class PatientToothStatus(models.Model):
    class Status(models.TextChoices):
        HEALTHY = "healthy", "Healthy"
        CARIES = "caries", "Caries"
        RESTORED = "restored", "Restored"
        CROWNED = "crowned", "Crowned"
        ROOT_CANAL_TREATED = "root_canal_treated", "Root canal treated"
        MISSING = "missing", "Missing"
        EXTRACTED = "extracted", "Extracted"
        IMPLANT = "implant", "Implant"
        FRACTURED = "fractured", "Fractured"
        UNDER_OBSERVATION = "under_observation", "Under observation"
        UNTREATED = "untreated", "Untreated"
        NEEDS_EVALUATION = "needs_evaluation", "Needs evaluation"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    patient_id = models.UUIDField(db_index=True)
    tooth = models.ForeignKey(Tooth, on_delete=models.PROTECT, related_name="patient_statuses")
    status = models.CharField(max_length=24, choices=Status.choices)
    recorded_on = models.DateField(default=clinic_localdate)
    note = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_patient_tooth_statuses",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="updated_patient_tooth_statuses",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("patient_id", "tooth"),
                name="trm_patient_tooth_status_uniq",
            )
        ]
        indexes = [models.Index(fields=("patient_id", "tooth"), name="trm_patient_tooth_idx")]

    def __str__(self) -> str:
        return f"{self.patient_id}: {self.tooth.fdi_code} ({self.status})"


class PatientToothStatusHistory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    patient_id = models.UUIDField(db_index=True)
    tooth = models.ForeignKey(Tooth, on_delete=models.PROTECT, related_name="status_history")
    old_status = models.CharField(max_length=24, blank=True, default="")
    new_status = models.CharField(max_length=24)
    before_data = models.JSONField(null=True, blank=True)
    after_data = models.JSONField(default=dict)
    note = models.CharField(max_length=250, blank=True, default="")
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="patient_tooth_status_history",
    )
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("changed_at", "id")
        indexes = [
            models.Index(
                fields=("patient_id", "tooth", "changed_at"), name="trm_pt_status_hist_idx"
            )
        ]

    def __str__(self) -> str:
        return f"{self.patient_id}: {self.tooth.fdi_code} ({self.old_status} → {self.new_status})"


class PatientToothSurfaceStatus(models.Model):
    """Current clinical status for one anatomical surface of a patient's tooth."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    patient_id = models.UUIDField(db_index=True)
    tooth = models.ForeignKey(
        Tooth, on_delete=models.PROTECT, related_name="patient_surface_statuses"
    )
    surface_code = models.CharField(max_length=1, choices=TreatmentItemTooth.Surface.choices)
    status = models.CharField(max_length=24, choices=PatientToothStatus.Status.choices)
    recorded_on = models.DateField(default=clinic_localdate)
    note = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_patient_tooth_surface_statuses",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="updated_patient_tooth_surface_statuses",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("patient_id", "tooth", "surface_code"),
                name="trm_pt_surf_status_uniq",
            )
        ]
        indexes = [models.Index(fields=("patient_id", "tooth"), name="trm_pt_surface_idx")]

    def __str__(self) -> str:
        return f"{self.patient_id}: {self.tooth.fdi_code} {self.surface_code} ({self.status})"


class PatientToothSurfaceStatusHistory(models.Model):
    """Append-only history for patient-specific anatomical surface status changes."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    patient_id = models.UUIDField(db_index=True)
    tooth = models.ForeignKey(
        Tooth, on_delete=models.PROTECT, related_name="surface_status_history"
    )
    surface_code = models.CharField(max_length=1, choices=TreatmentItemTooth.Surface.choices)
    old_status = models.CharField(max_length=24, blank=True, default="")
    new_status = models.CharField(max_length=24, choices=PatientToothStatus.Status.choices)
    before_data = models.JSONField(null=True, blank=True)
    after_data = models.JSONField(default=dict)
    note = models.CharField(max_length=250, blank=True, default="")
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="patient_tooth_surface_status_history",
    )
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("changed_at", "id")
        indexes = [
            models.Index(
                fields=("patient_id", "tooth", "surface_code", "changed_at"),
                name="trm_pt_surface_hist_idx",
            )
        ]

    def __str__(self) -> str:
        return (
            f"{self.patient_id}: {self.tooth.fdi_code} {self.surface_code} "
            f"({self.old_status} → {self.new_status})"
        )


class DentalNotationPreference(models.Model):
    class Notation(models.TextChoices):
        FDI = "fdi", "FDI"
        PALMER = "palmer", "Palmer"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="dental_notation_preference",
    )
    notation = models.CharField(max_length=8, choices=Notation.choices, default=Notation.FDI)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"{self.user_id}: {self.notation}"


class LaboratoryOrder(models.Model):
    """Patient-linked external laboratory work, without financial postings."""

    class Status(models.TextChoices):
        SENT = "sent", "Sent"
        RECEIVED = "received", "Received"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    patient_id = models.UUIDField(db_index=True)
    laboratory_name = models.CharField(max_length=200)
    work_description = models.CharField(max_length=250)
    work_types = models.JSONField(default=list, blank=True)
    tooth_numbers = models.JSONField(default=list, blank=True)
    shade = models.CharField(max_length=30, blank=True, default="")
    sent_on = models.DateField()
    expected_on = models.DateField()
    received_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.SENT)
    note = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_lab_orders",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="updated_lab_orders",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("expected_on", "pk")
        constraints = [
            models.CheckConstraint(
                condition=Q(expected_on__gte=F("sent_on")),
                name="trm_lab_expected_after_sent",
            ),
            models.CheckConstraint(
                condition=Q(
                    status="received", received_on__gte=F("sent_on"), received_on__isnull=False
                )
                | Q(status__in=("sent", "cancelled"), received_on__isnull=True),
                name="trm_lab_received_state",
            ),
        ]
        indexes = [
            models.Index(fields=("status", "expected_on"), name="trm_lab_state_due_idx"),
            models.Index(fields=("patient_id", "expected_on"), name="trm_lab_patient_due_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.laboratory_name}: {self.work_description}"
