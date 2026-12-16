"""Transactional patient file-number allocation."""

from typing import Any

from django.db import transaction

from dr_saadat.apps.patients.models import Patient, PatientNumberSequence


@transaction.atomic
def create_patient(*, actor: Any, values: dict[str, Any]) -> Patient:
    PatientNumberSequence.objects.get_or_create(pk=1, defaults={"next_value": 1})
    sequence = PatientNumberSequence.objects.select_for_update().get(pk=1)
    number = sequence.next_value
    if not 1 <= number <= 99_999_999:
        raise ValueError("Patient file-number sequence exhausted.")
    sequence.next_value = number + 1
    sequence.save(update_fields=["next_value"])
    return Patient.objects.create(
        file_number=str(number),
        created_by=actor,
        updated_by=actor,
        **values,
    )
