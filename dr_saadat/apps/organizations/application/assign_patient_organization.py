from typing import Any

from django.db import transaction
from django.utils import timezone

from dr_saadat.apps.organizations.models import PatientOrganizationHistory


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
