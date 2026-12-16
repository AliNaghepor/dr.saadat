"""Patient visibility contracts for the treatments bounded context."""

from collections.abc import Iterable, Mapping
from uuid import UUID

from django.db.models import Q, QuerySet, Value
from django.db.models.functions import Concat

from dr_saadat.apps.patients.application.appointment_references import (
    lock_patient,
    patient_exists,
)
from dr_saadat.apps.patients.models import Patient


def is_visible_patient(patient_id: UUID) -> bool:
    """Return whether a patient record exists."""
    return Patient.objects.filter(pk=patient_id).exists()


__all__ = [
    "patient_exists",
    "is_visible_patient",
    "lock_patient",
]


def get_claim_patient_labels(patient_ids: Iterable[UUID]) -> dict[UUID, dict[str, str]]:
    """Only patient display labels for an already permission-checked claim queue."""
    return {
        patient_id: {"file_number": number, "full_name": f"{first} {last}".strip()}
        for patient_id, number, first, last in Patient.objects.filter(pk__in=patient_ids)
        .order_by()
        .values_list("pk", "file_number", "first_name", "last_name")
    }


def get_patient_physical_receipt_status(
    patient_ids: Iterable[UUID],
) -> dict[UUID, dict[str, bool]]:
    """Patient-level receipt flags; these do not identify a file or a referral."""
    return {
        patient_id: {"before": before, "after": after, "cbct": cbct}
        for patient_id, before, after, cbct in Patient.objects.filter(pk__in=patient_ids)
        .order_by()
        .values_list(
            "pk",
            "physical_pre_treatment_photo_received",
            "physical_post_treatment_photo_received",
            "physical_cbct_received",
        )
    }


def search_claim_patient_ids(query: str) -> QuerySet:
    """Subquery of identifiers matching allowed claim-history search fields."""
    return (
        Patient.objects.annotate(claim_name=Concat("first_name", Value(" "), "last_name"))
        .filter(Q(file_number__icontains=query) | Q(claim_name__icontains=query))
        .order_by()
        .values("pk")
    )


def get_claim_print_patient(patient_id: UUID) -> Mapping[str, object] | None:
    """Only fields needed for printing an already permission-checked claim referral."""
    return (
        Patient.objects.filter(pk=patient_id)
        .values("id", "first_name", "last_name", "file_number", "national_id", "mobile", "landline")
        .first()
    )
