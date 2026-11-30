"""Patient visibility contracts for the treatments bounded context."""

from typing import Any
from uuid import UUID

from dr_saadat.apps.patients.application.appointment_references import (
    is_active_patient,
    lock_active_patient,
)
from dr_saadat.apps.patients.models import Patient


def is_visible_patient(patient_id: UUID, *, include_archived: bool = False) -> bool:
    queryset = Patient.objects.filter(pk=patient_id)
    if not include_archived:
        queryset = queryset.filter(is_archived=False)
    return queryset.exists()


def visible_patient_ids(*, include_archived: bool = False) -> Any:
    queryset = Patient.objects.all()
    if not include_archived:
        queryset = queryset.filter(is_archived=False)
    return queryset.values_list("pk", flat=True)


__all__ = [
    "is_active_patient",
    "is_visible_patient",
    "lock_active_patient",
    "visible_patient_ids",
]
