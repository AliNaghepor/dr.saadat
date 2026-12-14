from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("audit", "0001_initial")]
    operations = [
        migrations.CreateModel(
            name="AuditTrackingSequence",
            fields=[
                ("prefix", models.CharField(max_length=3, primary_key=True, serialize=False)),
                ("last_number", models.PositiveBigIntegerField(default=0)),
            ],
        ),
        migrations.AddField(
            model_name="auditevent",
            name="tracking_code",
            field=models.CharField(max_length=24, unique=True, null=True, editable=False),
        ),
    ]
