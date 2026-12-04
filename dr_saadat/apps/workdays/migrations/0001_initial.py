"""Create workday lifecycle and immutable financial snapshots."""

import uuid
from typing import Any

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


WORKDAY_GUARD_SQL = """
CREATE OR REPLACE FUNCTION workdays_validate_transition()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    actor_allowed boolean;
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Workday records cannot be deleted'
            USING ERRCODE = '55000';
    END IF;

    IF TG_OP = 'INSERT' THEN
        IF NEW.state <> 'open'
           OR NEW.closed_at IS NOT NULL
           OR NEW.closed_by_id IS NOT NULL
           OR NEW.closed_by_label_snapshot <> ''
           OR NEW.reopened_by_id IS NOT NULL
           OR NEW.reopen_reason <> '' THEN
            RAISE EXCEPTION 'A workday must be opened by the system before it can be closed'
                USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;

    IF NEW.id IS DISTINCT FROM OLD.id
       OR NEW.business_date IS DISTINCT FROM OLD.business_date
       OR NEW.opened_at IS DISTINCT FROM OLD.opened_at
       OR NEW.opened_by_id IS DISTINCT FROM OLD.opened_by_id THEN
        RAISE EXCEPTION 'Workday identity and opening fields are immutable'
            USING ERRCODE = '55000';
    END IF;

    IF NEW.state IS NOT DISTINCT FROM OLD.state THEN
        RAISE EXCEPTION 'Workday rows may only change through a state transition'
            USING ERRCODE = '55000';
    END IF;

    IF OLD.state = 'open' AND NEW.state = 'closed' THEN
        IF NEW.closed_at IS NULL OR NEW.closed_by_id IS NULL
           OR length(btrim(NEW.closed_by_label_snapshot)) NOT BETWEEN 1 AND 160
           OR NEW.reopened_by_id IS NOT NULL OR NEW.reopen_reason <> '' THEN
            RAISE EXCEPTION 'A workday close requires a complete actor snapshot'
                USING ERRCODE = '23514';
        END IF;
        SELECT (
            u.is_active AND (
                u.is_superuser OR EXISTS (
                    SELECT 1
                      FROM identity_identityprofile p
                      JOIN identity_identityprofile_roles pr ON pr.identityprofile_id = p.id
                      JOIN identity_role r ON r.id = pr.role_id
                     WHERE p.user_id = u.id
                       AND p.is_locked IS FALSE
                       AND r.code = 'manager'
                       AND r.is_active IS TRUE
                )
            )
        ) INTO actor_allowed FROM auth_user u WHERE u.id = NEW.closed_by_id;
        IF COALESCE(actor_allowed, FALSE) IS NOT TRUE THEN
            RAISE EXCEPTION 'Only an active manager may close a workday'
                USING ERRCODE = '42501';
        END IF;
        IF NOT EXISTS (
            SELECT 1
              FROM workdays_workdayclosesnapshot s
             WHERE s.workday_id = NEW.id
               AND s.captured_by_id = NEW.closed_by_id
               AND s.version = (
                   SELECT MAX(latest.version)
                     FROM workdays_workdayclosesnapshot latest
                    WHERE latest.workday_id = NEW.id
               )
        ) THEN
            RAISE EXCEPTION 'A workday close requires an immutable close snapshot'
                USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;

    IF OLD.state = 'closed' AND NEW.state = 'open' THEN
        IF NEW.reopened_by_id IS NULL
           OR length(btrim(NEW.reopen_reason)) NOT BETWEEN 3 AND 500
           OR NEW.closed_at IS DISTINCT FROM OLD.closed_at
           OR NEW.closed_by_id IS DISTINCT FROM OLD.closed_by_id
           OR NEW.closed_by_label_snapshot IS DISTINCT FROM OLD.closed_by_label_snapshot THEN
            RAISE EXCEPTION 'A workday reopen requires a reason and preserves the previous close'
                USING ERRCODE = '23514';
        END IF;
        SELECT (
            u.is_active AND (
                u.is_superuser OR EXISTS (
                    SELECT 1
                      FROM identity_identityprofile p
                      JOIN identity_identityprofile_roles pr ON pr.identityprofile_id = p.id
                      JOIN identity_role r ON r.id = pr.role_id
                     WHERE p.user_id = u.id
                       AND p.is_locked IS FALSE
                       AND r.code = 'manager'
                       AND r.is_active IS TRUE
                )
            )
        ) INTO actor_allowed FROM auth_user u WHERE u.id = NEW.reopened_by_id;
        IF COALESCE(actor_allowed, FALSE) IS NOT TRUE THEN
            RAISE EXCEPTION 'Only an active manager may reopen a workday'
                USING ERRCODE = '42501';
        END IF;
        RETURN NEW;
    END IF;

    RAISE EXCEPTION 'Invalid workday state transition' USING ERRCODE = '23514';
END;
$$;

CREATE OR REPLACE FUNCTION workdays_reject_immutable_history()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Workday events and financial snapshots are append-only'
        USING ERRCODE = '55000';
END;
$$;

CREATE OR REPLACE FUNCTION workdays_validate_event()
RETURNS trigger LANGUAGE plpgsql AS $workday$
DECLARE
    current_state text;
    day_date date;
BEGIN
    SELECT state, business_date
      INTO current_state, day_date
      FROM workdays_workday
     WHERE id = NEW.workday_id;
    IF NOT FOUND OR current_state IS DISTINCT FROM NEW.new_state
       OR day_date IS DISTINCT FROM NEW.business_date THEN
        RAISE EXCEPTION 'Workday event must match the persisted workday state and date'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$workday$;

CREATE OR REPLACE FUNCTION workdays_validate_close_snapshot()
RETURNS trigger LANGUAGE plpgsql AS $workday$
DECLARE
    workday_state text;
    expected_version integer;
    actor_allowed boolean;
BEGIN
    SELECT state
      INTO workday_state
      FROM workdays_workday
     WHERE id = NEW.workday_id
     FOR UPDATE;
    IF NOT FOUND OR workday_state <> 'open' THEN
        RAISE EXCEPTION 'A close snapshot can only be appended to an open workday'
            USING ERRCODE = '23514';
    END IF;

    SELECT COALESCE(MAX(version), 0) + 1
      INTO expected_version
      FROM workdays_workdayclosesnapshot
     WHERE workday_id = NEW.workday_id;
    IF NEW.version <> expected_version THEN
        RAISE EXCEPTION 'Workday close snapshot versions must be consecutive'
            USING ERRCODE = '23514';
    END IF;

    SELECT (
        u.is_active AND (
            u.is_superuser OR EXISTS (
                SELECT 1
                  FROM identity_identityprofile p
                  JOIN identity_identityprofile_roles pr ON pr.identityprofile_id = p.id
                  JOIN identity_role r ON r.id = pr.role_id
                 WHERE p.user_id = u.id
                   AND p.is_locked IS FALSE
                   AND r.code = 'manager'
                   AND r.is_active IS TRUE
            )
        )
    ) INTO actor_allowed FROM auth_user u WHERE u.id = NEW.captured_by_id;
    IF COALESCE(actor_allowed, FALSE) IS NOT TRUE THEN
        RAISE EXCEPTION 'Only an active manager may capture a workday close snapshot'
            USING ERRCODE = '42501';
    END IF;
    RETURN NEW;
END;
$workday$;

CREATE OR REPLACE FUNCTION workdays_validate_treatment_snapshot()
RETURNS trigger LANGUAGE plpgsql AS $workday$
DECLARE
    item_status text;
    item_date date;
    item_name text;
    item_code text;
    item_gross numeric;
    item_patient_share numeric;
    item_insurer_share numeric;
    item_waiver numeric;
    item_insurance_only boolean;
    actor_allowed boolean;
BEGIN
    SELECT
        ti.status,
        ts.session_date,
        ti.treatment_name_snapshot,
        ti.treatment_code_snapshot,
        ti.treatment_price_snapshot - ti.discount_amount,
        ti.patient_share,
        ti.insurance_share,
        ti.insurance_only_waiver_amount,
        ti.insurance_only
      INTO
        item_status,
        item_date,
        item_name,
        item_code,
        item_gross,
        item_patient_share,
        item_insurer_share,
        item_waiver,
        item_insurance_only
      FROM treatments_treatmentitem ti
      JOIN treatments_treatmentsession ts ON ts.id = ti.session_id
     WHERE ti.id = NEW.treatment_item_id;
    IF NOT FOUND OR item_status <> 'completed'
       OR item_date IS DISTINCT FROM NEW.service_date
       OR item_name IS DISTINCT FROM NEW.treatment_name_snapshot
       OR item_code IS DISTINCT FROM NEW.treatment_code_snapshot
       OR item_gross IS DISTINCT FROM NEW.gross_amount
       OR item_patient_share IS DISTINCT FROM NEW.patient_share
       OR item_insurer_share IS DISTINCT FROM NEW.insurer_share
       OR item_waiver IS DISTINCT FROM NEW.insurance_only_waiver_amount
       OR item_insurance_only IS DISTINCT FROM NEW.insurance_only THEN
        RAISE EXCEPTION 'Treatment financial snapshot must match a completed treatment item'
            USING ERRCODE = '23514';
    END IF;

    SELECT (
        u.is_active AND (
            u.is_superuser OR EXISTS (
                SELECT 1
                  FROM identity_identityprofile p
                 WHERE p.user_id = u.id
                   AND p.is_locked IS FALSE
            )
        )
    ) INTO actor_allowed FROM auth_user u WHERE u.id = NEW.captured_by_id;
    IF COALESCE(actor_allowed, FALSE) IS NOT TRUE THEN
        RAISE EXCEPTION 'Treatment financial snapshot actor must be active and unlocked'
            USING ERRCODE = '42501';
    END IF;
    RETURN NEW;
END;
$workday$;

CREATE TRIGGER workdays_lifecycle_transition_guard
BEFORE INSERT OR UPDATE OR DELETE ON workdays_workday
FOR EACH ROW EXECUTE FUNCTION workdays_validate_transition();

CREATE TRIGGER workdays_event_state_guard
BEFORE INSERT ON workdays_workdayevent
FOR EACH ROW EXECUTE FUNCTION workdays_validate_event();

CREATE TRIGGER workdays_close_snapshot_state_guard
BEFORE INSERT ON workdays_workdayclosesnapshot
FOR EACH ROW EXECUTE FUNCTION workdays_validate_close_snapshot();

CREATE TRIGGER workdays_treatment_snapshot_state_guard
BEFORE INSERT ON workdays_treatmentfinancialsnapshot
FOR EACH ROW EXECUTE FUNCTION workdays_validate_treatment_snapshot();

CREATE TRIGGER workdays_event_append_only
BEFORE UPDATE OR DELETE ON workdays_workdayevent
FOR EACH ROW EXECUTE FUNCTION workdays_reject_immutable_history();

CREATE TRIGGER workdays_close_snapshot_append_only
BEFORE UPDATE OR DELETE ON workdays_workdayclosesnapshot
FOR EACH ROW EXECUTE FUNCTION workdays_reject_immutable_history();

CREATE TRIGGER workdays_treatment_snapshot_append_only
BEFORE UPDATE OR DELETE ON workdays_treatmentfinancialsnapshot
FOR EACH ROW EXECUTE FUNCTION workdays_reject_immutable_history();
"""

DROP_GUARD_SQL = """
DROP TRIGGER IF EXISTS workdays_treatment_snapshot_append_only ON workdays_treatmentfinancialsnapshot;
DROP TRIGGER IF EXISTS workdays_close_snapshot_append_only ON workdays_workdayclosesnapshot;
DROP TRIGGER IF EXISTS workdays_treatment_snapshot_state_guard ON workdays_treatmentfinancialsnapshot;
DROP TRIGGER IF EXISTS workdays_close_snapshot_state_guard ON workdays_workdayclosesnapshot;
DROP TRIGGER IF EXISTS workdays_event_state_guard ON workdays_workdayevent;
DROP TRIGGER IF EXISTS workdays_event_append_only ON workdays_workdayevent;
DROP TRIGGER IF EXISTS workdays_lifecycle_transition_guard ON workdays_workday;
DROP FUNCTION IF EXISTS workdays_validate_treatment_snapshot();
DROP FUNCTION IF EXISTS workdays_validate_close_snapshot();
DROP FUNCTION IF EXISTS workdays_validate_event();
DROP FUNCTION IF EXISTS workdays_reject_immutable_history();
DROP FUNCTION IF EXISTS workdays_validate_transition();
"""


def add_permissions_and_backfill(apps: Any, schema_editor: Any) -> None:
    alias = schema_editor.connection.alias
    permission_model = apps.get_model("identity", "PermissionCode")
    for code, description in (
        ("workday.date.view", "Can view clinic workday state and close snapshots"),
        ("workday.close", "Can close the clinic workday"),
        ("workday.reopen", "Can reopen a closed clinic workday with a reason"),
    ):
        permission_model.objects.using(alias).get_or_create(
            code=code, defaults={"description": description}
        )

    item_model = apps.get_model("treatments", "TreatmentItem")
    snapshot_model = apps.get_model("workdays", "TreatmentFinancialSnapshot")
    pending = item_model.objects.using(alias).filter(status="completed").select_related("session")
    rows = []
    for item in pending.iterator():
        gross = item.treatment_price_snapshot - item.discount_amount
        rows.append(
            snapshot_model(
                id=uuid.uuid4(),
                treatment_item_id=item.pk,
                treatment_session_id=item.session_id,
                service_date=item.session.session_date,
                treatment_name_snapshot=item.treatment_name_snapshot,
                treatment_code_snapshot=item.treatment_code_snapshot,
                gross_amount=gross,
                patient_share=item.patient_share,
                insurer_share=item.insurance_share,
                insurance_only_waiver_amount=item.insurance_only_waiver_amount,
                insurance_only=item.insurance_only,
                captured_by_id=item.updated_by_id,
            )
        )
    snapshot_model.objects.using(alias).bulk_create(rows, batch_size=500)


def remove_permissions(apps: Any, schema_editor: Any) -> None:
    alias = schema_editor.connection.alias
    apps.get_model("identity", "PermissionCode").objects.using(alias).filter(
        code__in=("workday.date.view", "workday.close", "workday.reopen")
    ).delete()


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("identity", "0003_organization_permissions"),
        ("treatments", "0011_treatment_insurance_only_read_permission"),
    ]

    operations = [
        migrations.CreateModel(
            name="Workday",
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
                ("business_date", models.DateField(unique=True)),
                (
                    "state",
                    models.CharField(
                        choices=[("open", "Open"), ("closed", "Closed")],
                        default="open",
                        max_length=8,
                    ),
                ),
                ("opened_at", models.DateTimeField()),
                ("closed_at", models.DateTimeField(blank=True, null=True)),
                (
                    "closed_by_label_snapshot",
                    models.CharField(blank=True, default="", max_length=160),
                ),
                ("reopen_reason", models.CharField(blank=True, default="", max_length=500)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "closed_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="closed_workdays",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "opened_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="opened_workdays",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "reopened_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="reopened_workdays",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ("-business_date",)},
        ),
        migrations.CreateModel(
            name="WorkdayEvent",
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
                (
                    "event_kind",
                    models.CharField(
                        choices=[
                            ("system_opened", "System opened"),
                            ("closed", "Closed"),
                            ("reopened", "Reopened"),
                        ],
                        max_length=16,
                    ),
                ),
                ("previous_state", models.CharField(blank=True, default="", max_length=8)),
                ("new_state", models.CharField(max_length=8)),
                ("actor_label_snapshot", models.CharField(max_length=160)),
                ("business_date", models.DateField()),
                ("local_time", models.TimeField()),
                ("reason", models.CharField(blank=True, default="", max_length=500)),
                ("snapshot_version", models.PositiveIntegerField(blank=True, null=True)),
                ("occurred_at", models.DateTimeField(auto_now_add=True)),
                (
                    "actor",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="workday_events",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "workday",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="events",
                        to="workdays.workday",
                    ),
                ),
            ],
            options={"ordering": ("occurred_at", "pk")},
        ),
        migrations.CreateModel(
            name="WorkdayCloseSnapshot",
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
                ("version", models.PositiveIntegerField()),
                ("totals", models.JSONField()),
                ("totals_sha256", models.CharField(max_length=64)),
                ("captured_at", models.DateTimeField(auto_now_add=True)),
                (
                    "captured_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="workday_close_snapshots",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "workday",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="snapshots",
                        to="workdays.workday",
                    ),
                ),
            ],
            options={"ordering": ("workday", "version")},
        ),
        migrations.CreateModel(
            name="TreatmentFinancialSnapshot",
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
                ("service_date", models.DateField(db_index=True)),
                ("treatment_name_snapshot", models.CharField(max_length=250)),
                (
                    "treatment_code_snapshot",
                    models.CharField(blank=True, default="", max_length=64),
                ),
                ("gross_amount", models.DecimalField(decimal_places=2, max_digits=16)),
                ("patient_share", models.DecimalField(decimal_places=2, max_digits=16)),
                ("insurer_share", models.DecimalField(decimal_places=2, max_digits=16)),
                (
                    "insurance_only_waiver_amount",
                    models.DecimalField(decimal_places=2, default=0, max_digits=16),
                ),
                ("insurance_only", models.BooleanField(default=False)),
                ("captured_at", models.DateTimeField(auto_now_add=True)),
                (
                    "captured_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="captured_treatment_financial_snapshots",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "treatment_item",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="workday_financial_snapshot",
                        to="treatments.treatmentitem",
                    ),
                ),
                (
                    "treatment_session",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="financial_snapshots",
                        to="treatments.treatmentsession",
                    ),
                ),
            ],
            options={"ordering": ("service_date", "captured_at", "pk")},
        ),
        migrations.AddConstraint(
            model_name="workday",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(
                        closed_at__isnull=True,
                        closed_by__isnull=True,
                        closed_by_label_snapshot="",
                    )
                    | models.Q(
                        closed_at__isnull=False,
                        closed_by__isnull=False,
                        closed_by_label_snapshot__gt="",
                    )
                ),
                name="workday_close_identity_complete",
            ),
        ),
        migrations.AddConstraint(
            model_name="workday",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(reopened_by__isnull=True, reopen_reason="")
                    | models.Q(reopened_by__isnull=False, reopen_reason__gt="")
                ),
                name="workday_reopen_reason_complete",
            ),
        ),
        migrations.AddConstraint(
            model_name="workday",
            constraint=models.CheckConstraint(
                condition=models.Q(state__in=("open", "closed")),
                name="workday_state_valid",
            ),
        ),
        migrations.AddIndex(
            model_name="workday",
            index=models.Index(fields=["state", "-business_date"], name="workday_state_date_idx"),
        ),
        migrations.AddConstraint(
            model_name="workdayevent",
            constraint=models.UniqueConstraint(
                fields=("workday",),
                condition=models.Q(event_kind="system_opened"),
                name="workday_system_open_event_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="workdayevent",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(
                        event_kind="system_opened",
                        previous_state="",
                        new_state="open",
                        actor__isnull=True,
                        reason="",
                        snapshot_version__isnull=True,
                    )
                    | models.Q(
                        event_kind="closed",
                        previous_state="open",
                        new_state="closed",
                        actor__isnull=False,
                        reason="",
                        snapshot_version__gt=0,
                    )
                    | models.Q(
                        event_kind="reopened",
                        previous_state="closed",
                        new_state="open",
                        actor__isnull=False,
                        reason__gt="",
                        snapshot_version__gt=0,
                    )
                ),
                name="workday_event_transition_valid",
            ),
        ),
        migrations.AddIndex(
            model_name="workdayevent",
            index=models.Index(fields=["workday", "occurred_at"], name="workday_event_time_idx"),
        ),
        migrations.AddConstraint(
            model_name="workdayclosesnapshot",
            constraint=models.UniqueConstraint(
                fields=("workday", "version"),
                name="workday_snapshot_version_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="workdayclosesnapshot",
            constraint=models.CheckConstraint(
                condition=models.Q(version__gt=0),
                name="workday_snapshot_version_positive",
            ),
        ),
        migrations.AddConstraint(
            model_name="treatmentfinancialsnapshot",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    gross_amount__gte=0,
                    insurance_only_waiver_amount__gte=0,
                    insurer_share__gte=0,
                    patient_share__gte=0,
                ),
                name="workday_treatment_snapshot_nonnegative",
            ),
        ),
        migrations.AddConstraint(
            model_name="treatmentfinancialsnapshot",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    gross_amount=(
                        models.F("patient_share")
                        + models.F("insurer_share")
                        + models.F("insurance_only_waiver_amount")
                    )
                ),
                name="workday_treatment_snapshot_balanced",
            ),
        ),
        migrations.AddIndex(
            model_name="treatmentfinancialsnapshot",
            index=models.Index(fields=["service_date"], name="workday_treatment_date_idx"),
        ),
        migrations.RunPython(add_permissions_and_backfill, remove_permissions),
        migrations.RunSQL(WORKDAY_GUARD_SQL, DROP_GUARD_SQL),
    ]
