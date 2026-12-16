"""Clinic-local timezone resolution and strict wall-clock conversion."""

from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone


def clinic_timezone() -> ZoneInfo:
    """Return the configured clinic IANA timezone, falling back to project default."""
    from dr_saadat.apps.clinic.models import ClinicProfile

    configured_name = (
        ClinicProfile.objects.order_by("pk").values_list("timezone", flat=True).first()
    )
    return ZoneInfo(configured_name or settings.TIME_ZONE)


def clinic_localtime(value: datetime | None = None) -> datetime:
    """Convert an aware instant to the clinic's local timezone."""
    instant = timezone.now() if value is None else value
    if timezone.is_naive(instant):
        raise ValueError("clinic_localtime requires an aware datetime.")
    return timezone.localtime(instant, clinic_timezone())


def clinic_localdate(value: datetime | None = None) -> date:
    """Return the clinic-local calendar date for an aware instant or now."""
    return clinic_localtime(value).date()


def clinic_make_aware(value: datetime) -> datetime:
    """Resolve a naive clinic wall-clock datetime, rejecting DST gaps and folds.

    A nonexistent local time has no valid UTC round trip. An ambiguous local time
    maps to two distinct instants and must be disambiguated by the caller rather
    than silently choosing one offset.
    """
    if timezone.is_aware(value):
        raise ValueError("clinic_make_aware expects a naive local datetime.")

    zone = clinic_timezone()
    candidates: list[datetime] = []
    for fold in (0, 1):
        candidate = value.replace(tzinfo=zone, fold=fold)
        round_trip = candidate.astimezone(UTC).astimezone(zone).replace(tzinfo=None)
        if round_trip == value:
            candidates.append(candidate)

    unique_instants = {candidate.astimezone(UTC) for candidate in candidates}
    if not unique_instants:
        raise ValueError("The local datetime does not exist in the clinic timezone.")
    if len(unique_instants) > 1:
        raise ValueError("The local datetime is ambiguous in the clinic timezone.")
    return candidates[0]
