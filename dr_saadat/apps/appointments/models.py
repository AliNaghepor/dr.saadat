"""Appointment scheduling and independent follow-up history."""

import uuid

from django.conf import settings
from django.db import models


class AppointmentNumberSequence(models.Model):
    """Single-installation, row-locked appointment number allocator."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    next_value = models.PositiveBigIntegerField(default=1)

    def __str__(self) -> str:
        return f"Appointment number sequence (next={self.next_value})"

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(id=1), name="appt_seq_singleton"),
        ]


class Appointment(models.Model):
    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        CONFIRMED = "confirmed", "Confirmed"
        ATTENDED = "attended", "Attended"
        NO_SHOW = "no_show", "No show"
        CANCELLED = "cancelled", "Cancelled"
        RESCHEDULED = "rescheduled", "Rescheduled"

    class FollowupStatus(models.TextChoices):
        NOT_CONTACTED = "not_contacted", "Not contacted"
        CONTACTED = "contacted", "Contacted"
        NO_ANSWER = "no_answer", "No answer"
        WAITING_PATIENT = "waiting_patient", "Waiting for patient"
        CONFIRMED = "confirmed", "Confirmed"
        NEEDS_FOLLOW_UP = "needs_follow_up", "Needs follow-up"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    appointment_number = models.CharField(max_length=10, unique=True, editable=False)
    # References across bounded contexts are UUIDs, not cross-module ORM FKs.
    patient_id = models.UUIDField(null=True, blank=True, db_index=True)
    temporary_patient_info = models.JSONField(default=dict, blank=True)
    doctor_id = models.UUIDField(db_index=True)
    appointment_date = models.DateField()
    start_time = models.TimeField()
    duration_minutes = models.PositiveSmallIntegerField(default=1)
    reason = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.SCHEDULED)
    followup_status = models.CharField(
        max_length=24, choices=FollowupStatus.choices, default=FollowupStatus.NOT_CONTACTED
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_appointments"
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="updated_appointments"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("appointment_date", "start_time", "pk")
        constraints = [
            models.CheckConstraint(
                condition=models.Q(duration_minutes__gt=0, duration_minutes__lte=480),
                name="appt_duration_valid",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(patient_id__isnull=False, temporary_patient_info={})
                    | (
                        models.Q(patient_id__isnull=True)
                        & ~models.Q(temporary_patient_info={})
                    )
                ),
                name="appt_exactly_one_patient_source",
            ),
        ]
        indexes = [
            models.Index(
                fields=("doctor_id", "appointment_date", "start_time"),
                name="appt_doc_day_time_idx",
            ),
            models.Index(fields=("patient_id", "appointment_date"), name="appt_patient_day_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.appointment_number} — {self.appointment_date} {self.start_time}"


class AppointmentHistory(models.Model):
    class ChangeType(models.TextChoices):
        STATUS = "status", "Appointment status"
        FOLLOWUP = "followup", "Follow-up status"

    appointment = models.ForeignKey(
        Appointment, on_delete=models.PROTECT, related_name="history"
    )
    change_type = models.CharField(max_length=16, choices=ChangeType.choices)
    old_value = models.CharField(max_length=24, blank=True)
    new_value = models.CharField(max_length=24)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="appointment_history_changes",
    )
    changed_at = models.DateTimeField(auto_now_add=True)
    note = models.CharField(max_length=250, blank=True)

    def __str__(self) -> str:
        return f"{self.appointment.appointment_number}: {self.change_type}"

    class Meta:
        ordering = ("-changed_at", "-pk")
        indexes = [
            models.Index(fields=("appointment", "-changed_at"), name="appt_history_idx"),
        ]
