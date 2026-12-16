"""Remove only leading zeros from existing file numbers; never renumber patients."""

import unicodedata
from typing import Any

from django.db import migrations

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_TEXT = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ۀ": "ه", "ة": "ه"})


def normalize_file_numbers(apps: Any, schema_editor: Any) -> None:
    alias = schema_editor.connection.alias
    Patient = apps.get_model("patients", "Patient")
    Sequence = apps.get_model("patients", "PatientNumberSequence")
    sequence = Sequence.objects.using(alias).select_for_update().get(pk=1)
    patients = Patient.objects.using(alias).select_for_update().order_by("pk")
    numbers: set[int] = set()
    # Preflight every number before modifying any row. This also catches
    # collisions such as an imported "1" coexisting with "00000001".
    for old in patients.values_list("file_number", flat=True).iterator(chunk_size=2000):
        if not old.isascii() or not old.isdigit() or not 1 <= int(old) <= 99_999_999:
            raise RuntimeError("Invalid patient file number; migration requires review.")
        number = int(old)
        if number in numbers:
            raise RuntimeError("Duplicate numeric patient file number; migration requires review.")
        numbers.add(number)
    for patient in patients.iterator(chunk_size=1000):
        new = str(int(patient.file_number))
        if new == patient.file_number:
            continue
        document = " ".join(
            value
            for value in (
                new,
                patient.national_id,
                patient.alternate_identifier,
                patient.first_name,
                patient.last_name,
                patient.father_name,
                patient.mobile,
            )
            if value
        )
        document = unicodedata.normalize("NFKC", document.translate(_DIGITS))
        document = " ".join(document.translate(_TEXT).replace("\u200c", " ").split()).casefold()
        patients.filter(pk=patient.pk).update(file_number=new, search_document=document)
    next_value = max(sequence.next_value, max(numbers, default=0) + 1)
    if next_value != sequence.next_value:
        sequence.next_value = next_value
        sequence.save(using=alias, update_fields=["next_value"])


class Migration(migrations.Migration):
    atomic = True
    dependencies = [("patients", "0005_patient_sequence_positive")]
    # Do not silently restore zero padding on downgrade; use a verified backup
    # for rollback. Historical receipts and audit snapshots are not rewritten.
    operations = [migrations.RunPython(normalize_file_numbers)]
