from typing import Any

import django.db.models.deletion
from django.db import migrations, models


def migrate_legacy_organizations(apps: Any, schema_editor: Any) -> None:
    patient_model = apps.get_model("patients", "Patient")
    organization_model = apps.get_model("organizations", "Organization")
    history_model = apps.get_model("organizations", "PatientOrganizationHistory")
    database = schema_editor.connection.alias

    patients = patient_model.objects.using(database).exclude(organization_name="")
    for patient in patients.iterator():
        name = patient.organization_name.strip()
        if not name:
            continue
        organization = (
            organization_model.objects.using(database).filter(name__iexact=name).first()
        )
        if organization is None:
            organization = organization_model.objects.using(database).create(
                name=name,
                created_by_id=patient.created_by_id,
                updated_by_id=patient.updated_by_id,
            )
        patient.organization_id = organization.pk
        patient.save(using=database, update_fields=["organization"])
        history_model.objects.using(database).create(
            patient_id=patient.pk,
            organization_id=organization.pk,
            assigned_at=patient.created_at,
            changed_by_id=patient.updated_by_id,
        )


def reverse_legacy_organizations(apps: Any, schema_editor: Any) -> None:
    patient_model = apps.get_model("patients", "Patient")
    database = schema_editor.connection.alias
    patients = patient_model.objects.using(database).select_related("organization")
    for patient in patients.iterator():
        patient.organization_name = patient.organization.name if patient.organization_id else ""
        patient.save(using=database, update_fields=["organization_name"])


class Migration(migrations.Migration):
    dependencies = [
        ("organizations", "0001_initial"),
        ("patients", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="patient",
            name="organization",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="patients",
                to="organizations.organization",
            ),
        ),
        migrations.RunPython(migrate_legacy_organizations, reverse_legacy_organizations),
        migrations.RemoveField(model_name="patient", name="organization_name"),
    ]
