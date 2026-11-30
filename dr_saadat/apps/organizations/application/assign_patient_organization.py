from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import QuerySet
from django.utils import timezone

from dr_saadat.apps.organizations.models import Organization, PatientOrganizationHistory


@transaction.atomic
def synchronize_patient_organization(
    *,
    patient: Any,
    actor: Any,
    previous_organization_id: int | None,
) -> None:
    """Close the old assignment period and append the new current assignment."""
    current_organization_id = patient.organization_id
    if current_organization_id == previous_organization_id:
        return

    now = timezone.now()
    PatientOrganizationHistory.objects.filter(
        patient_id=patient.pk,
        ended_at__isnull=True,
    ).update(ended_at=now)
    if current_organization_id is not None:
        PatientOrganizationHistory.objects.create(
            patient_id=patient.pk,
            organization_id=current_organization_id,
            assigned_at=now,
            changed_by=actor,
        )


def get_active_organizations() -> QuerySet[Organization]:
    """Return assignable organizations for patient intake and updates."""
    return Organization.objects.filter(is_active=True)


def get_patient_organization_history(patient_id: UUID) -> list[dict[str, Any]]:
    """Return a stable read contract without exposing organization ORM models."""
    history = PatientOrganizationHistory.objects.filter(patient_id=patient_id).select_related(
        "organization"
    )
    return [
        {
            "id": item.pk,
            "organization_id": item.organization_id,
            "organization_name": item.organization.name,
            "assigned_at": item.assigned_at,
            "ended_at": item.ended_at,
            "changed_by_id": item.changed_by_id,
        }
        for item in history
    ]
