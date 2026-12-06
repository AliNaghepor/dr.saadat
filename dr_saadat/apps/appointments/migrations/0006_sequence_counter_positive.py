from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("appointments", "0005_appointment_minute_precision"),
    ]

    operations = [
        migrations.AddConstraint(
            model_name="appointmentnumbersequence",
            constraint=models.CheckConstraint(
                condition=models.Q(("next_value__gte", 1)),
                name="appt_seq_next_positive",
            ),
        ),
    ]
