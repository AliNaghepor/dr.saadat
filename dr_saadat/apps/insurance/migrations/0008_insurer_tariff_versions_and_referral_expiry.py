"""Add insurer-owned tariff versions and referral-level insurer expiry."""

import uuid
from typing import Any

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import Q


def backfill_referral_insurer(apps: Any, schema_editor: Any) -> None:
    Referral = apps.get_model("insurance", "InsuranceReferral")
    alias = schema_editor.connection.alias
    referrals = Referral.objects.using(alias).select_related("contract")
    for referral in referrals.iterator():
        referral.insurer_id = referral.contract.insurer_id
        referral.expires_at = referral.contract.valid_to
        referral.save(using=alias, update_fields=["insurer", "expires_at"])


class Migration(migrations.Migration):
    dependencies = [
        ("insurance", "0006_insurance_referrals"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="InsuranceTariffVersion",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("version_number", models.PositiveIntegerField()),
                ("is_active", models.BooleanField(default=False)),
                ("notes", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_insurance_tariff_versions",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "insurer",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="tariff_versions",
                        to="insurance.insurer",
                    ),
                ),
            ],
            options={"ordering": ("-version_number",)},
        ),
        migrations.AddConstraint(
            model_name="insurancetariffversion",
            constraint=models.UniqueConstraint(
                fields=("insurer", "version_number"),
                name="ins_tariff_ver_insurer_num_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="insurancetariffversion",
            constraint=models.UniqueConstraint(
                condition=Q(is_active=True),
                fields=("insurer",),
                name="ins_tariff_one_active_per_insurer",
            ),
        ),
        migrations.AddConstraint(
            model_name="insurancetariffversion",
            constraint=models.CheckConstraint(
                condition=Q(version_number__gte=1),
                name="ins_insurer_tariff_ver_positive",
            ),
        ),
        migrations.AddIndex(
            model_name="insurancetariffversion",
            index=models.Index(
                fields=["insurer", "is_active", "-version_number"],
                name="ins_tariff_ver_active_idx",
            ),
        ),
        migrations.CreateModel(
            name="InsuranceTariffItem",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("code", models.CharField(max_length=64)),
                ("description", models.CharField(max_length=500)),
                ("price_rial", models.PositiveBigIntegerField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "tariff_version",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="items",
                        to="insurance.insurancetariffversion",
                    ),
                ),
            ],
            options={"ordering": ("code", "pk")},
        ),
        migrations.AddConstraint(
            model_name="insurancetariffitem",
            constraint=models.UniqueConstraint(
                fields=("tariff_version", "code"),
                name="ins_tariff_item_version_code_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="insurancetariffitem",
            constraint=models.CheckConstraint(
                condition=Q(price_rial__gte=0),
                name="ins_tariff_item_price_nonnegative",
            ),
        ),
        migrations.AddIndex(
            model_name="insurancetariffitem",
            index=models.Index(
                fields=["tariff_version", "code"],
                name="ins_tariff_item_code_idx",
            ),
        ),
        migrations.AddField(
            model_name="insurancereferral",
            name="insurer",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="referrals",
                to="insurance.insurer",
            ),
        ),
        migrations.AddField(
            model_name="insurancereferral",
            name="expires_at",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name="insurancereferral",
            name="contract",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="referrals",
                to="insurance.insurancecontract",
            ),
        ),
        migrations.RunPython(backfill_referral_insurer, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="insurancereferral",
            name="insurer",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="referrals",
                to="insurance.insurer",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="insurancereferral",
            name="ins_ref_contract_number_uniq",
        ),
        migrations.AddConstraint(
            model_name="insurancereferral",
            constraint=models.UniqueConstraint(
                condition=Q(contract__isnull=False),
                fields=("contract", "referral_number"),
                name="ins_ref_contract_number_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="insurancereferral",
            constraint=models.UniqueConstraint(
                condition=Q(contract__isnull=True),
                fields=("insurer", "referral_number"),
                name="ins_ref_insurer_number_uniq",
            ),
        ),
        migrations.RemoveIndex(
            model_name="insurancereferral",
            name="ins_ref_contract_sent_idx",
        ),
        migrations.AddIndex(
            model_name="insurancereferral",
            index=models.Index(
                fields=["insurer", "sent_at"],
                name="ins_ref_insurer_sent_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="insurancereferral",
            index=models.Index(
                fields=["expires_at", "sent_at"],
                name="ins_ref_expiry_sent_idx",
            ),
        ),
    ]
