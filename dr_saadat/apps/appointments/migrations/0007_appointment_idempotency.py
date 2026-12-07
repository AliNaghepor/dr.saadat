from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("appointments", "0006_sequence_counter_positive"),
    ]

    operations = [
        migrations.AddField(
            model_name="appointment",
            name="idempotency_key",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="appointment",
            name="idempotency_request_hash",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddConstraint(
            model_name="appointment",
            constraint=models.UniqueConstraint(
                condition=~models.Q(idempotency_key=""),
                fields=("created_by", "idempotency_key"),
                name="appt_actor_idem_key_uniq",
            ),
        ),
    ]
