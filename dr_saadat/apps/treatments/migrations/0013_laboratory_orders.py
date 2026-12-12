import uuid

import django.db.models.deletion
from django.apps.registry import Apps
from django.conf import settings
from django.db import migrations, models
from django.db.backends.base.schema import BaseDatabaseSchemaEditor
from django.db.models import F, Q


def register_lab_permissions(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    alias = schema_editor.connection.alias
    permissions = apps.get_model("identity", "PermissionCode").objects.using(alias)
    roles = apps.get_model("identity", "Role").objects.using(alias)
    for code, description in (
        ("treatments.lab.read", "View laboratory orders"),
        ("treatments.lab.create", "Record laboratory dispatch"),
        ("treatments.lab.update", "Update laboratory due dates and receive work"),
        ("treatments.lab.cancel", "Cancel laboratory orders"),
    ):
        permission, _ = permissions.get_or_create(
            code=code,
            defaults={"description": description, "is_active": True},
        )
        for role in roles.filter(code="manager"):
            role.permissions.add(permission)


class Migration(migrations.Migration):
    dependencies = [
        ("treatments", "0012_treatment_reception_visibility"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="LaboratoryOrder",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("patient_id", models.UUIDField(db_index=True)),
                ("laboratory_name", models.CharField(max_length=200)),
                ("work_description", models.CharField(max_length=250)),
                ("sent_on", models.DateField()),
                ("expected_on", models.DateField()),
                ("received_on", models.DateField(blank=True, null=True)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("sent", "Sent"),
                            ("received", "Received"),
                            ("cancelled", "Cancelled"),
                        ],
                        default="sent",
                        max_length=12,
                    ),
                ),
                ("note", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_lab_orders",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="updated_lab_orders",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ("expected_on", "pk"),
                "indexes": [
                    models.Index(fields=["status", "expected_on"], name="trm_lab_state_due_idx"),
                    models.Index(
                        fields=["patient_id", "expected_on"], name="trm_lab_patient_due_idx"
                    ),
                ],
                "constraints": [
                    models.CheckConstraint(
                        condition=Q(expected_on__gte=F("sent_on")),
                        name="trm_lab_expected_after_sent",
                    ),
                    models.CheckConstraint(
                        condition=Q(
                            status="received",
                            received_on__gte=F("sent_on"),
                            received_on__isnull=False,
                        )
                        | Q(status__in=("sent", "cancelled"), received_on__isnull=True),
                        name="trm_lab_received_state",
                    ),
                ],
            },
        ),
        migrations.RunPython(register_lab_permissions, migrations.RunPython.noop),
    ]
