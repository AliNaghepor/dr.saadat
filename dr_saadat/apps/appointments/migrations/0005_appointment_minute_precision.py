import dr_saadat.apps.appointments.constants
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("appointments", "0004_appointment_workflows"),
    ]

    operations = [
        migrations.AlterField(
            model_name="appointment",
            name="start_time",
            field=models.TimeField(
                validators=[dr_saadat.apps.appointments.constants.validate_appointment_minute_precision]
            ),
        ),
        migrations.AddConstraint(
            model_name="appointment",
            constraint=models.CheckConstraint(
                condition=models.Q(("start_time__second", 0)),
                name="appt_start_minute_precision",
            ),
        ),
    ]
