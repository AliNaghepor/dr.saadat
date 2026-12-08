"""Regression tests for released schema upgrades with synthetic legacy rows.

These tests deliberately migrate the isolated PostgreSQL test database backwards
to a pre-upgrade schema, seed historical rows through Django's historical app
registry, and then exercise both the forward upgrade and a rollback/forward
round trip. They must never run against DATABASE_URL.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from django.conf import settings
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


@pytest.mark.django_db(transaction=True)
def test_insurance_referral_upgrade_backfills_insurer_and_expiry_without_data_loss() -> None:
    """0008 copies insurer/expiry from each legacy contract and preserves referral history."""
    legacy_targets = [("insurance", "0006_insurance_referrals")]
    latest_executor = MigrationExecutor(connection)
    latest_targets = latest_executor.loader.graph.leaf_nodes()

    try:
        latest_executor.migrate(legacy_targets)
        legacy_apps = latest_executor.loader.project_state(legacy_targets).apps

        user_app_label, user_model_name = settings.AUTH_USER_MODEL.split(".")
        User = legacy_apps.get_model(user_app_label, user_model_name)
        Insurer = legacy_apps.get_model("insurance", "Insurer")
        Contract = legacy_apps.get_model("insurance", "InsuranceContract")
        Referral = legacy_apps.get_model("insurance", "InsuranceReferral")
        ReferralHistory = legacy_apps.get_model("insurance", "InsuranceReferralStatusHistory")

        actor = User.objects.create(username="migration-upgrade-actor")
        insurer_with_expiry = Insurer.objects.create(
            code="MIG-UPGRADE-A",
            name="Migration insurer with contract expiry",
            created_by_id=actor.pk,
            updated_by_id=actor.pk,
        )
        insurer_without_expiry = Insurer.objects.create(
            code="MIG-UPGRADE-B",
            name="Migration insurer without contract expiry",
            created_by_id=actor.pk,
            updated_by_id=actor.pk,
        )
        expiring_contract = Contract.objects.create(
            insurer_id=insurer_with_expiry.pk,
            contract_number="MIG-CONTRACT-A",
            name="Legacy expiring contract",
            valid_from=date(2025, 1, 1),
            valid_to=date(2027, 3, 20),
            status="active",
            created_by_id=actor.pk,
            updated_by_id=actor.pk,
        )
        open_ended_contract = Contract.objects.create(
            insurer_id=insurer_without_expiry.pk,
            contract_number="MIG-CONTRACT-B",
            name="Legacy open-ended contract",
            valid_from=date(2025, 1, 1),
            valid_to=None,
            status="active",
            created_by_id=actor.pk,
            updated_by_id=actor.pk,
        )

        sent_at = datetime(2026, 11, 12, 9, 30, tzinfo=timezone.utc)
        sent_referral = Referral.objects.create(
            patient_id=uuid4(),
            referral_number="MIG-REF-SENT",
            policy_number="POLICY-001",
            cap_amount_rial=850_000,
            franchise_percent=Decimal("12.50"),
            notes="Legacy referral with a sent event",
            contract_id=expiring_contract.pk,
            created_by_id=actor.pk,
            sent_at=sent_at,
            sent_by_id=actor.pk,
        )
        draft_referral = Referral.objects.create(
            patient_id=uuid4(),
            referral_number="MIG-REF-DRAFT",
            policy_number="POLICY-002",
            cap_amount_rial=420_000,
            franchise_percent=Decimal("0.00"),
            notes="Legacy draft referral without an expiry",
            contract_id=open_ended_contract.pk,
            created_by_id=actor.pk,
        )
        ReferralHistory.objects.create(
            referral_id=sent_referral.pk,
            action="sent",
            changed_by_id=actor.pk,
            note="Existing history must survive the schema upgrade",
        )

        original_rows = {
            str(row.pk): {
                "patient_id": row.patient_id,
                "referral_number": row.referral_number,
                "policy_number": row.policy_number,
                "cap_amount_rial": row.cap_amount_rial,
                "franchise_percent": row.franchise_percent,
                "notes": row.notes,
                "contract_id": row.contract_id,
                "created_by_id": row.created_by_id,
                "sent_at": row.sent_at,
                "sent_by_id": row.sent_by_id,
            }
            for row in (sent_referral, draft_referral)
        }
        expected_derived = {
            str(sent_referral.pk): (insurer_with_expiry.pk, date(2027, 3, 20)),
            str(draft_referral.pk): (insurer_without_expiry.pk, None),
        }

        # Upgrade all apps to the repository's current migration leaves.
        executor = MigrationExecutor(connection)
        executor.migrate(latest_targets)
        latest_apps = executor.loader.project_state(latest_targets).apps
        LatestReferral = latest_apps.get_model("insurance", "InsuranceReferral")
        LatestHistory = latest_apps.get_model("insurance", "InsuranceReferralStatusHistory")

        def assert_latest_state() -> None:
            for referral_id, expected in original_rows.items():
                row = LatestReferral.objects.get(pk=referral_id)
                assert {
                    "patient_id": row.patient_id,
                    "referral_number": row.referral_number,
                    "policy_number": row.policy_number,
                    "cap_amount_rial": row.cap_amount_rial,
                    "franchise_percent": row.franchise_percent,
                    "notes": row.notes,
                    "contract_id": row.contract_id,
                    "created_by_id": row.created_by_id,
                    "sent_at": row.sent_at,
                    "sent_by_id": row.sent_by_id,
                } == expected
                assert (row.insurer_id, row.expires_at) == expected_derived[referral_id]

            history = LatestHistory.objects.get(referral_id=sent_referral.pk)
            assert history.action == "sent"
            assert history.changed_by_id == actor.pk
            assert history.note == "Existing history must survive the schema upgrade"
            assert LatestHistory.objects.filter(referral_id=draft_referral.pk).count() == 0

        assert_latest_state()

        # Exercise the documented rollback-to-legacy-schema and re-upgrade path.
        executor = MigrationExecutor(connection)
        executor.migrate(legacy_targets)
        rolled_back_apps = executor.loader.project_state(legacy_targets).apps
        RolledBackReferral = rolled_back_apps.get_model("insurance", "InsuranceReferral")
        assert RolledBackReferral.objects.filter(pk__in=original_rows).count() == 2

        executor = MigrationExecutor(connection)
        executor.migrate(latest_targets)
        latest_apps = executor.loader.project_state(latest_targets).apps
        LatestReferral = latest_apps.get_model("insurance", "InsuranceReferral")
        LatestHistory = latest_apps.get_model("insurance", "InsuranceReferralStatusHistory")
        assert_latest_state()
    finally:
        # Always restore the disposable test database to the complete current graph.
        restore_executor = MigrationExecutor(connection)
        restore_executor.migrate(restore_executor.loader.graph.leaf_nodes())
