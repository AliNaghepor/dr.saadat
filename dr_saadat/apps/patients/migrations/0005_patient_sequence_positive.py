from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("patients", "0004_remove_patient_archiving"),
    ]

    operations = [
        migrations.AddConstraint(
            model_name="patientnumbersequence",
            constraint=models.CheckConstraint(
                condition=models.Q(("next_value__gte", 1)),
                name="patients_sequence_next_positive",
            ),
        ),
    ]
