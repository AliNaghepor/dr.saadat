"""Versioned, immutable Iranian official-holiday calendar packages."""

from django.conf import settings
from django.db import models


class IranCalendarPackage(models.Model):
    release_sequence = models.PositiveBigIntegerField(unique=True)
    version = models.CharField(max_length=64, unique=True)
    schema_version = models.PositiveSmallIntegerField(default=1)
    source = models.CharField(max_length=200)
    source_url = models.URLField(max_length=500)
    valid_from = models.DateField()
    valid_until = models.DateField()
    content_sha256 = models.CharField(max_length=64)
    signing_key_id = models.CharField(max_length=100)
    signature = models.CharField(max_length=128)
    installed_at = models.DateTimeField(auto_now_add=True)
    installed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="installed_iran_calendar_packages",
    )

    class Meta:
        ordering = ("-release_sequence",)
        constraints = [
            models.CheckConstraint(
                condition=models.Q(valid_from__lte=models.F("valid_until")),
                name="calendar_package_date_range_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(schema_version=1),
                name="calendar_package_schema_supported",
            ),
        ]

    def __str__(self) -> str:
        return f"Iran calendar {self.version}"


class IranCalendarHoliday(models.Model):
    class Kind(models.TextChoices):
        NATIONAL = "national", "National"
        RELIGIOUS = "religious", "Religious"
        MOURNING = "mourning", "Mourning"
        OTHER = "other", "Other"

    package = models.ForeignKey(
        IranCalendarPackage, on_delete=models.PROTECT, related_name="holidays"
    )
    date = models.DateField()
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=16, choices=Kind.choices)

    class Meta:
        ordering = ("date", "title")
        constraints = [
            models.UniqueConstraint(
                fields=("package", "date", "title"),
                name="calendar_package_holiday_uniq",
            ),
        ]
        indexes = [models.Index(fields=("date",), name="calendar_holiday_date_idx")]

    def __str__(self) -> str:
        return f"{self.date}: {self.title}"


class ActiveIranCalendarPackage(models.Model):
    """Mutable pointer to the currently selected immutable package."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    package = models.ForeignKey(IranCalendarPackage, on_delete=models.PROTECT)
    activated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(id=1), name="calendar_active_singleton"),
        ]

    def __str__(self) -> str:
        return f"Active Iran calendar: {self.package.version}"
