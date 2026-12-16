from importlib import import_module

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import connection, transaction

from dr_saadat.apps.patients.application.patient_numbers import create_patient
from dr_saadat.apps.patients.models import Patient, PatientNumberSequence

migrate_numbers = import_module(
    "dr_saadat.apps.patients.migrations.0006_unpadded_file_numbers"
).normalize_file_numbers


@pytest.mark.django_db
def test_existing_numbers_are_normalized_without_changing_patient_ids_or_reusing_numbers() -> None:
    user = get_user_model().objects.create_user(username="migration-user")
    patient = Patient.objects.create(
        file_number="00000012",
        alternate_identifier="TEST-12",
        first_name="Test",
        last_name="Patient",
        created_by=user,
        updated_by=user,
    )
    old_id = patient.pk
    PatientNumberSequence.objects.update_or_create(pk=1, defaults={"next_value": 20})
    with transaction.atomic():
        migrate_numbers(apps, connection.schema_editor(atomic=False))
    patient.refresh_from_db()
    assert patient.pk == old_id
    assert patient.file_number == "12"
    assert patient.search_document.startswith("12 ")
    new = create_patient(
        actor=user,
        values={"alternate_identifier": "TEST-20", "first_name": "Next", "last_name": "Patient"},
    )
    assert new.file_number == "20"


@pytest.mark.django_db
def test_numeric_collision_fails_without_modifying_patients() -> None:
    user = get_user_model().objects.create_user(username="collision-user")
    PatientNumberSequence.objects.get_or_create(pk=1)
    for number in ("00000001", "1"):
        Patient.objects.create(
            file_number=number,
            alternate_identifier="TEST-" + number,
            first_name="Test",
            last_name="Patient",
            created_by=user,
            updated_by=user,
        )
    with pytest.raises(RuntimeError, match="Duplicate numeric"):
        with transaction.atomic():
            migrate_numbers(apps, connection.schema_editor(atomic=False))
    assert set(Patient.objects.values_list("file_number", flat=True)) == {"00000001", "1"}
