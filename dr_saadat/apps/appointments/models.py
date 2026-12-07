"""Appointment scheduling and independent follow-up history."""

import uuid

from django.conf import settings
from django.db import models

from dr_saadat.apps.appointments.constants import (
    DEFAULT_APPOINTMENT_DURATION_MINUTES,
    MAX_APPOINTMENT_DURATION_MINUTES,
    MIN_APPOINTMENT_DURATION_MINUTES,
    validate_appointment_minute_precision,
)


class AppointmentNumberSequence(models.Model):
    """Single-installation, row-locked appointment number allocator."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    next_value = models.PositiveBigIntegerField(default=1)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(id=1), name="appt_seq_singleton"),
            models.CheckConstraint(
                condition=models.Q(next_value__gte=1),
                name="appt_seq_next_positive",
            ),
        ]

    def __str__(self) -> str:
        return f"Appointment number sequence (next={self.next_value})"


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
    idempotency_key = models.CharField(max_length=128, blank=True, default="")
    idempotency_request_hash = models.CharField(max_length=64, blank=True, default="")
    # References across bounded contexts are UUIDs, not cross-module ORM FKs.
    patient_id = models.UUIDField(null=True, blank=True, db_index=True)
    temporary_patient_info = models.JSONField(default=dict, blank=True)
    doctor_id = models.UUIDField(db_index=True)
    appointment_date = models.DateField()
    start_time = models.TimeField(validators=[validate_appointment_minute_precision])
    duration_minutes = models.PositiveSmallIntegerField(
        default=DEFAULT_APPOINTMENT_DURATION_MINUTES
    )
    reason = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.SCHEDULED)
    followup_status = models.CharField(
        max_length=24, choices=FollowupStatus.choices, default=FollowupStatus.NOT_CONTACTED
    )
    rescheduled_to = models.OneToOneField(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="rescheduled_from"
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
            models.UniqueConstraint(
                fields=("created_by", "idempotency_key"),
                condition=~models.Q(idempotency_key=""),
                name="appt_actor_idem_key_uniq",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    duration_minutes__gt=MIN_APPOINTMENT_DURATION_MINUTES - 1,
                    duration_minutes__lte=MAX_APPOINTMENT_DURATION_MINUTES,
                ),
                name="appt_duration_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(start_time__second=0),
                name="appt_start_minute_precision",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(patient_id__isnull=False, temporary_patient_info={})
                    | (models.Q(patient_id__isnull=True) & ~models.Q(temporary_patient_info={}))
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
        PATIENT_LINK = "patient_link", "Temporary patient linked to a patient record"

    appointment = models.ForeignKey(Appointment, on_delete=models.PROTECT, related_name="history")
    change_type = models.CharField(max_length=16, choices=ChangeType.choices)
    old_value = models.CharField(max_length=64, blank=True)
    new_value = models.CharField(max_length=64)
    temporary_patient_snapshot = models.JSONField(default=dict, blank=True)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="appointment_history_changes",
    )
    changed_at = models.DateTimeField(auto_now_add=True)
    note = models.CharField(max_length=250, blank=True)

    class Meta:
        ordering = ("-changed_at", "-pk")
        indexes = [
            models.Index(fields=("appointment", "-changed_at"), name="appt_history_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.appointment.appointment_number}: {self.change_type}"


class DoctorWeeklySchedule(models.Model):
    """One doctor's recurring weekly working interval and optional break."""

    WEEKDAYS = [
        (0, "Monday"),
        (1, "Tuesday"),
        (2, "Wednesday"),
        (3, "Thursday"),
        (4, "Friday"),
        (5, "Saturday"),
        (6, "Sunday"),
    ]

    doctor_id = models.UUIDField(db_index=True)
    weekday = models.PositiveSmallIntegerField(choices=WEEKDAYS)
    is_working = models.BooleanField(default=True)
    start_time = models.TimeField(
        null=True, blank=True, validators=[validate_appointment_minute_precision]
    )
    end_time = models.TimeField(
        null=True, blank=True, validators=[validate_appointment_minute_precision]
    )
    break_start = models.TimeField(
        null=True, blank=True, validators=[validate_appointment_minute_precision]
    )
    break_end = models.TimeField(
        null=True, blank=True, validators=[validate_appointment_minute_precision]
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="updated_doctor_schedules"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("doctor_id", "weekday")
        constraints = [
            models.UniqueConstraint(fields=("doctor_id", "weekday"), name="appt_doc_weekday_uniq"),
            models.CheckConstraint(
                condition=models.Q(weekday__gte=0, weekday__lte=6),
                name="appt_weekday_range_valid",
            ),
            models.CheckConstraint(
                condition=(models.Q(start_time__isnull=True) | models.Q(start_time__second=0))
                & (models.Q(end_time__isnull=True) | models.Q(end_time__second=0))
                & (models.Q(break_start__isnull=True) | models.Q(break_start__second=0))
                & (models.Q(break_end__isnull=True) | models.Q(break_end__second=0)),
                name="appt_weekly_minute_precision",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        is_working=False,
                        start_time__isnull=True,
                        end_time__isnull=True,
                        break_start__isnull=True,
                        break_end__isnull=True,
                    )
                    | (
                        models.Q(is_working=True)
                        & models.Q(start_time__isnull=False, end_time__isnull=False)
                        & models.Q(start_time__lt=models.F("end_time"))
                        & (
                            models.Q(break_start__isnull=True, break_end__isnull=True)
                            | (
                                models.Q(break_start__isnull=False, break_end__isnull=False)
                                & models.Q(break_start__lt=models.F("break_end"))
                                & models.Q(break_start__gte=models.F("start_time"))
                                & models.Q(break_end__lte=models.F("end_time"))
                            )
                        )
                    )
                ),
                name="appt_weekly_hours_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"Doctor {self.doctor_id} — weekday {self.weekday}"


class DoctorScheduleException(models.Model):
    """A date-specific closure or replacement working interval for one doctor."""

    doctor_id = models.UUIDField(db_index=True)
    exception_date = models.DateField()
    is_working = models.BooleanField(default=False)
    start_time = models.TimeField(
        null=True, blank=True, validators=[validate_appointment_minute_precision]
    )
    end_time = models.TimeField(
        null=True, blank=True, validators=[validate_appointment_minute_precision]
    )
    break_start = models.TimeField(
        null=True, blank=True, validators=[validate_appointment_minute_precision]
    )
    break_end = models.TimeField(
        null=True, blank=True, validators=[validate_appointment_minute_precision]
    )
    reason = models.CharField(max_length=250, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_schedule_exceptions",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="updated_schedule_exceptions",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("exception_date", "doctor_id")
        constraints = [
            models.UniqueConstraint(
                fields=("doctor_id", "exception_date"), name="appt_doc_exception_date_uniq"
            ),
            models.CheckConstraint(
                condition=(models.Q(start_time__isnull=True) | models.Q(start_time__second=0))
                & (models.Q(end_time__isnull=True) | models.Q(end_time__second=0))
                & (models.Q(break_start__isnull=True) | models.Q(break_start__second=0))
                & (models.Q(break_end__isnull=True) | models.Q(break_end__second=0)),
                name="appt_exception_minute_precision",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        is_working=False,
                        start_time__isnull=True,
                        end_time__isnull=True,
                        break_start__isnull=True,
                        break_end__isnull=True,
                    )
                    | (
                        models.Q(is_working=True)
                        & models.Q(start_time__isnull=False, end_time__isnull=False)
                        & models.Q(start_time__lt=models.F("end_time"))
                        & (
                            models.Q(break_start__isnull=True, break_end__isnull=True)
                            | (
                                models.Q(break_start__isnull=False, break_end__isnull=False)
                                & models.Q(break_start__lt=models.F("break_end"))
                                & models.Q(break_start__gte=models.F("start_time"))
                                & models.Q(break_end__lte=models.F("end_time"))
                            )
                        )
                    )
                ),
                name="appt_exception_hours_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"Doctor {self.doctor_id} — exception {self.exception_date}"


class AppointmentSchedulingPolicy(models.Model):
    """Installation-wide explicit exceptions to configured doctor schedules."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    allow_outside_working_hours = models.BooleanField(default=False)
    allow_on_non_working_days = models.BooleanField(default=False)
    default_duration_minutes = models.PositiveSmallIntegerField(
        default=DEFAULT_APPOINTMENT_DURATION_MINUTES
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="updated_appointment_policy",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(id=1), name="appt_policy_singleton"),
            models.CheckConstraint(
                condition=models.Q(
                    default_duration_minutes__gt=MIN_APPOINTMENT_DURATION_MINUTES - 1,
                    default_duration_minutes__lte=MAX_APPOINTMENT_DURATION_MINUTES,
                ),
                name="appt_policy_duration_valid",
            ),
        ]

    def __str__(self) -> str:
        return "Appointment scheduling policy"


class CalendarPackage(models.Model):
    """A verified, versioned offline package for one Jalali calendar year."""

    calendar_year = models.PositiveSmallIntegerField()
    package_version = models.CharField(max_length=40)
    source_name = models.CharField(max_length=150)
    source_url = models.URLField(max_length=500)
    published_at = models.DateTimeField()
    received_at = models.DateTimeField(auto_now_add=True)
    day_count = models.PositiveSmallIntegerField()
    event_count = models.PositiveIntegerField()
    content_sha256 = models.CharField(max_length=64)
    signing_key_id = models.CharField(max_length=64)
    is_active = models.BooleanField(default=True)
    validated_at = models.DateTimeField()
    imported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="imported_calendar_packages",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-calendar_year", "-received_at")
        constraints = [
            models.CheckConstraint(
                condition=models.Q(calendar_year__gte=1300, calendar_year__lte=1500),
                name="appt_calendar_year_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(day_count__in=[365, 366]),
                name="appt_calendar_day_count_valid",
            ),
            models.UniqueConstraint(
                fields=("calendar_year", "package_version"),
                name="appt_calendar_year_version_uniq",
            ),
            models.UniqueConstraint(
                fields=("calendar_year",),
                condition=models.Q(is_active=True),
                name="appt_calendar_one_active_year",
            ),
        ]

    def __str__(self) -> str:
        return f"Jalali calendar {self.calendar_year} ({self.package_version})"


class CalendarDay(models.Model):
    """One day from a verified package; date is the Gregorian canonical date."""

    calendar_package = models.ForeignKey(
        CalendarPackage, on_delete=models.CASCADE, related_name="days"
    )
    date = models.DateField()
    jalali_year = models.PositiveSmallIntegerField()
    jalali_month = models.PositiveSmallIntegerField()
    jalali_day = models.PositiveSmallIntegerField()
    is_official_holiday = models.BooleanField(default=False)
    events = models.JSONField(default=list)

    class Meta:
        ordering = ("date",)
        constraints = [
            models.UniqueConstraint(
                fields=("calendar_package", "date"), name="appt_calendar_package_date_uniq"
            ),
            models.CheckConstraint(
                condition=models.Q(jalali_month__gte=1, jalali_month__lte=12),
                name="appt_calendar_month_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(jalali_day__gte=1, jalali_day__lte=31),
                name="appt_calendar_day_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=("jalali_year", "jalali_month", "jalali_day"),
                name="appt_calendar_jalali_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.jalali_year:04d}-{self.jalali_month:02d}-{self.jalali_day:02d}"
