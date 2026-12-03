"""Add insurance-letter reference and immutable snapshot to treatment items."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("treatments", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="treatmentitem",
            name="insurance_letter_id",
            field=models.UUIDField(blank=True, db_index=True, null=True),
        ),
        migrations.AddField(
            model_name="treatmentitem",
            name="insurance_letter_snapshot",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
