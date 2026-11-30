from typing import Any
import django.db.models.deletion
from django.db import migrations, models

def migrate_legacy_organizations(apps: Any, schema_editor: Any) -> None:
    Patient = apps.get_model("patients", "Patient")
    Organization = apps.get_model("organizations", "Organization")
    History = apps.get_model("organizations", "PatientOrganizationHistory")
    db = schema_editor.connection.alias
    for patient in Patient.objects.using(db).exclude(organization_name="").iterator():
        name = patient.organization_name.strip()
        if not name:
            continue
        organization = Organization.objects.using(db).filter(name__iexact=name).first()
        if organization is None:
            organization = Organization.objects.using(db).create(name=name, created_by_id=patient.created_by_id, updated_by_id=patient.updated_by_id)
        patient.organization_id = organization.pk
        patient.save(using=db, update_fields=["organization"])
        History.objects.using(db).create(patient_id=patient.pk, organization_id=organization.pk, assigned_at=patient.created_at, changed_by_id=patient.updated_by_id)

def reverse_legacy_organizations(apps: Any, schema_editor: Any) -> None:
    Patient = apps.get_model("patients", "Patient")
    db = schema_editor.connection.alias
    for patient in Patient.objects.using(db).select_related("organization").iterator():
        patient.organization_name = patient.organization.name if patient.organization_id else ""
        patient.save(using=db, update_fields=["organization_name"])

class Migration(migrations.Migration):
    dependencies = [("organizations", "0001_initial"), ("patients", "0001_initial")]
    operations = [
        migrations.AddField(model_name="patient", name="organization", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="patients", to="organizations.organization")),
        migrations.RunPython(migrate_legacy_organizations, reverse_legacy_organizations),
        migrations.RemoveField(model_name="patient", name="organization_name"),
    ]
