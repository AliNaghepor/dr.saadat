"""Clinic-local workday lifecycle and immutable daily financial snapshots."""

import hashlib
import json
import uuid
from typing import Any

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Workday(models.Model):
    class State(models.TextChoices):
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    business_date = models.DateField(unique=True)
    state = models.CharField(max_length=8, choices=State.choices, default=State.OPEN)
    opened_at = models.DateTimeField()
    opened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="opened_workdays",
    )
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="closed_workdays",
    )
    closed_by_label_snapshot = models.CharField(max_length=160, blank=True, default="")
    reopened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reopened_workdays",
    )
    reopen_reason = models.CharField(max_length=500, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-business_date",)
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(closed_at__isnull=True, closed_by__isnull=True, closed_by_label_snapshot="")
                    | Q(
                        closed_at__isnull=False,
                        closed_by__isnull=False,
                        closed_by_label_snapshot__gt="",
                    )
                ),
                name="workday_close_identity_complete",
            ),
            models.CheckConstraint(
                condition=(
                    Q(reopened_by__isnull=True, reopen_reason="")
                    | Q(reopened_by__isnull=False, reopen_reason__gt="")
                ),
                name="workday_reopen_reason_complete",
            ),
            models.CheckConstraint(
                condition=Q(state__in=("open", "closed")),
                name="workday_state_valid",
            ),
        ]
        indexes = [models.Index(fields=("state", "-business_date"), name="workday_state_date_idx")]

    def __str__(self) -> str:
        return f"{self.business_date}: {self.state}"


class WorkdayEvent(models.Model):
    class Kind(models.TextChoices):
        SYSTEM_OPENED = "system_opened", "System opened"
        CLOSED = "closed", "Closed"
        REOPENED = "reopened", "Reopened"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workday = models.ForeignKey(Workday, on_delete=models.PROTECT, related_name="events")
    event_kind = models.CharField(max_length=16, choices=Kind.choices)
    previous_state = models.CharField(max_length=8, blank=True, default="")
    new_state = models.CharField(max_length=8)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="workday_events",
    )
    actor_label_snapshot = models.CharField(max_length=160)
    business_date = models.DateField()
    local_time = models.TimeField()
    reason = models.CharField(max_length=500, blank=True, default="")
    snapshot_version = models.PositiveIntegerField(null=True, blank=True)
    occurred_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("occurred_at", "pk")
        constraints = [
            models.UniqueConstraint(
                fields=("workday",),
                condition=Q(event_kind="system_opened"),
                name="workday_system_open_event_uniq",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        event_kind="system_opened",
                        previous_state="",
                        new_state="open",
                        actor__isnull=True,
                        reason="",
                        snapshot_version__isnull=True,
                    )
                    | Q(
                        event_kind="closed",
                        previous_state="open",
                        new_state="closed",
                        actor__isnull=False,
                        reason="",
                        snapshot_version__gt=0,
                    )
                    | Q(
                        event_kind="reopened",
                        previous_state="closed",
                        new_state="open",
                        actor__isnull=False,
                        reason__gt="",
                        snapshot_version__gt=0,
                    )
                ),
                name="workday_event_transition_valid",
            ),
        ]
        indexes = [
            models.Index(fields=("workday", "occurred_at"), name="workday_event_time_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.workday.business_date}: {self.event_kind}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValueError("Workday events are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValueError("Workday events are append-only.")


class WorkdayCloseSnapshot(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workday = models.ForeignKey(Workday, on_delete=models.PROTECT, related_name="snapshots")
    version = models.PositiveIntegerField()
    totals = models.JSONField()
    totals_sha256 = models.CharField(max_length=64)
    captured_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="workday_close_snapshots",
    )
    captured_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("workday", "version")
        constraints = [
            models.UniqueConstraint(
                fields=("workday", "version"),
                name="workday_snapshot_version_uniq",
            ),
            models.CheckConstraint(
                condition=Q(version__gt=0),
                name="workday_snapshot_version_positive",
            ),
        ]

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValueError("Workday close snapshots are immutable.")
        canonical = json.dumps(
            self.totals,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        self.totals_sha256 = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValueError("Workday close snapshots are immutable.")

    def __str__(self) -> str:
        return f"{self.workday.business_date} snapshot v{self.version}"


class TreatmentFinancialSnapshot(models.Model):
    """Immutable financial allocation captured when a treatment item is completed."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    treatment_item = models.OneToOneField(
        "treatments.TreatmentItem",
        on_delete=models.PROTECT,
        related_name="workday_financial_snapshot",
    )
    treatment_session = models.ForeignKey(
        "treatments.TreatmentSession",
        on_delete=models.PROTECT,
        related_name="financial_snapshots",
    )
    service_date = models.DateField(db_index=True)
    treatment_name_snapshot = models.CharField(max_length=250)
    treatment_code_snapshot = models.CharField(max_length=64, blank=True, default="")
    gross_amount = models.DecimalField(max_digits=16, decimal_places=2)
    patient_share = models.DecimalField(max_digits=16, decimal_places=2)
    insurer_share = models.DecimalField(max_digits=16, decimal_places=2)
    insurance_only_waiver_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    insurance_only = models.BooleanField(default=False)
    captured_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="captured_treatment_financial_snapshots",
    )
    captured_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("service_date", "captured_at", "pk")
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    gross_amount__gte=0,
                    insurance_only_waiver_amount__gte=0,
                    insurer_share__gte=0,
                    patient_share__gte=0,
                ),
                name="workday_treatment_snapshot_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(
                    gross_amount=(
                        F("patient_share")
                        + F("insurer_share")
                        + F("insurance_only_waiver_amount")
                    )
                ),
                name="workday_treatment_snapshot_balanced",
            ),
        ]
        indexes = [
            models.Index(fields=("service_date",), name="workday_treatment_date_idx"),
        ]

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValueError("Treatment financial snapshots are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValueError("Treatment financial snapshots are immutable.")

    def __str__(self) -> str:
        return f"{self.service_date}: {self.treatment_name_snapshot}"
