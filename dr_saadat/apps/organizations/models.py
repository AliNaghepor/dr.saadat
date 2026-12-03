from django.conf import settings
from django.db import models
from django.db.models.functions import Lower


class Organization(models.Model):
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=32, blank=True, default="")
    phone = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)
    contact_person = models.CharField(max_length=150, blank=True)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_organizations",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="updated_organizations",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name", "pk")
        constraints = [
            models.UniqueConstraint(Lower("name"), name="organizations_name_ci_uniq"),
            models.UniqueConstraint(
                fields=("code",),
                condition=~models.Q(code=""),
                name="organizations_code_uniq",
            ),
        ]
        indexes = [models.Index(fields=("is_active", "name"), name="org_active_name_idx")]

    def __str__(self) -> str:
        return self.name


class PatientOrganizationHistory(models.Model):
    patient = models.ForeignKey(
        "patients.Patient",
        on_delete=models.PROTECT,
        related_name="organization_history",
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        related_name="patient_history",
    )
    assigned_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="patient_org_changes",
    )
    notes = models.CharField(max_length=250, blank=True)

    class Meta:
        ordering = ("-assigned_at", "-pk")
        constraints = [
            models.UniqueConstraint(
                fields=("patient",),
                condition=models.Q(ended_at__isnull=True),
                name="organizations_patient_current_uniq",
            ),
            models.CheckConstraint(
                condition=models.Q(ended_at__isnull=True)
                | models.Q(ended_at__gte=models.F("assigned_at")),
                name="organizations_history_valid_period",
            ),
        ]
        indexes = [models.Index(fields=("patient", "-assigned_at"), name="org_patient_hist_idx")]

    def __str__(self) -> str:
        return f"{self.patient_id} — {self.organization.name} ({self.assigned_at:%Y-%m-%d})"
