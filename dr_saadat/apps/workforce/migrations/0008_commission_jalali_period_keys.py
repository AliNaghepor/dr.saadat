from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("workforce", "0007_payroll_revisions_doctor_commission")]

    operations = [
        migrations.RemoveConstraint(
            model_name="doctorcommissionaccrual", name="workforce_comm_period_valid"
        ),
        migrations.RemoveConstraint(
            model_name="doctorcommissionpayment", name="workforce_comm_payment_period_valid"
        ),
        migrations.AlterField(
            model_name="doctorcommissionaccrual",
            name="period_key",
            field=models.CharField(max_length=8),
        ),
        migrations.AlterField(
            model_name="doctorcommissionpayment",
            name="period_key",
            field=models.CharField(max_length=8),
        ),
        migrations.AddConstraint(
            model_name="doctorcommissionaccrual",
            constraint=models.CheckConstraint(
                condition=models.Q(period_key__regex=r"^J?\d{4}-(0[1-9]|1[0-2])$"),
                name="workforce_comm_period_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="doctorcommissionpayment",
            constraint=models.CheckConstraint(
                condition=models.Q(period_key__regex=r"^J?\d{4}-(0[1-9]|1[0-2])$"),
                name="workforce_comm_payment_period_valid",
            ),
        ),
    ]
