"""Patient visibility and lifecycle contracts for other bounded contexts."""

from uuid import UUID

from django.db.models import QuerySet

from dr_saadat.apps.patients.models import Patient


def is_active_patient(patient_id: UUID) -> bool:
    return Patient.objects.filter(pk=patient_id, is_archived=False).exists()


def is_visible_patient(patient_id: UUID, *, include_archived: bool = False) -> bool:
    queryset = Patient.objects.filter(pk=patient_id)
    if not include_archived:
        queryset = queryset.filter(is_archived=False)
    return queryset.exists()


def visible_patient_ids(*, include_archived: bool = False) -> QuerySet[UUID]:
    queryset = Patient.objects.all()
    if not include_archived:
        queryset = queryset.filter(is_archived=False)
    return queryset.values_list("pk", flat=True)


def lock_active_patient(patient_id: UUID) -> bool:
    return (
        Patient.objects.select_for_update()
        .filter(pk=patient_id, is_archived=False)
        .only("pk")
        .first()
        is not None
    )
