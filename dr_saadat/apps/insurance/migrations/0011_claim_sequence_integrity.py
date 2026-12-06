from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("insurance", "0010_insurance_claims_and_receipts"),
    ]

    operations = [
        migrations.AddConstraint(
            model_name="insuranceclaimbatchsequence",
            constraint=models.CheckConstraint(
                condition=models.Q(("id", 1)),
                name="ins_claim_batch_sequence_singleton",
            ),
        ),
        migrations.AddConstraint(
            model_name="insuranceclaimbatchsequence",
            constraint=models.CheckConstraint(
                condition=models.Q(("next_number__gte", 1)),
                name="ins_claim_batch_sequence_positive",
            ),
        ),
    ]
