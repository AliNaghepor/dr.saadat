"""Create inventory catalogue, warehouse balances, and immutable movement ledger."""

import uuid
from typing import Any

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import F, Q

PERMISSIONS = [
    ("inventory.unit.view", "Can view inventory units"),
    ("inventory.unit.manage", "Can create inventory units"),
    ("inventory.warehouse.view", "Can view inventory warehouses"),
    ("inventory.warehouse.manage", "Can create inventory warehouses"),
    ("inventory.catalog.view", "Can view the inventory catalogue"),
    ("inventory.item.manage", "Can create, update, and deactivate inventory items"),
    ("inventory.stock.view", "Can view inventory balances and movements"),
    ("inventory.stock.receive", "Can record inbound inventory movements"),
    ("inventory.stock.issue", "Can record outbound inventory movements"),
    ("inventory.stock.transfer", "Can transfer stock between warehouses"),
    (
        "inventory.stock.consume_for_treatment",
        "Can record material consumption for completed treatments",
    ),
]


def add_permissions(apps: Any, schema_editor: Any) -> None:
    permission = apps.get_model("identity", "PermissionCode")
    manager = permission.objects.using(schema_editor.connection.alias)
    for code, description in PERMISSIONS:
        manager.get_or_create(code=code, defaults={"description": description, "is_active": True})


def remove_permissions(apps: Any, schema_editor: Any) -> None:
    permission = apps.get_model("identity", "PermissionCode")
    permission.objects.using(schema_editor.connection.alias).filter(
        code__in=[code for code, _ in PERMISSIONS]
    ).delete()


INVENTORY_GUARDS_SQL = """
CREATE OR REPLACE FUNCTION inventory_guard_item_unit_change()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    unit_precision smallint;
BEGIN
    SELECT decimal_places INTO unit_precision
      FROM inventory_inventoryunit
     WHERE id = NEW.unit_id;
    IF NEW.reorder_threshold <> trunc(NEW.reorder_threshold, unit_precision) THEN
        RAISE EXCEPTION 'Reorder threshold exceeds the precision allowed by the inventory unit.'
            USING ERRCODE = '23514', CONSTRAINT = 'inventory_item_unit_precision_guard';
    END IF;
    IF TG_OP = 'UPDATE' AND NEW.unit_id <> OLD.unit_id AND EXISTS (
        SELECT 1 FROM inventory_inventorymovement WHERE item_id = OLD.id
    ) THEN
        RAISE EXCEPTION 'An inventory item unit cannot change after stock movement history exists.'
            USING ERRCODE = '23514', CONSTRAINT = 'inventory_item_unit_history_guard';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER inventory_item_unit_precision_guard
BEFORE INSERT OR UPDATE OF unit_id, reorder_threshold ON inventory_inventoryitem
FOR EACH ROW EXECUTE FUNCTION inventory_guard_item_unit_change();

CREATE OR REPLACE FUNCTION inventory_reject_transfer_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Inventory transfers are append-only.'
        USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER inventory_transfer_append_only
BEFORE UPDATE OR DELETE ON inventory_inventorytransfer
FOR EACH ROW EXECUTE FUNCTION inventory_reject_transfer_mutation();

CREATE OR REPLACE FUNCTION inventory_assert_transfer_pair()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    movement_count integer;
BEGIN
    SELECT count(*) INTO movement_count
      FROM inventory_inventorymovement
     WHERE transfer_id = NEW.id;
    IF movement_count <> 2
       OR NOT EXISTS (
            SELECT 1 FROM inventory_inventorymovement
             WHERE transfer_id = NEW.id AND kind = 'transfer_out'
       )
       OR NOT EXISTS (
            SELECT 1 FROM inventory_inventorymovement
             WHERE transfer_id = NEW.id AND kind = 'transfer_in'
       ) THEN
        RAISE EXCEPTION 'An inventory transfer requires exactly one outbound and one inbound movement.'
            USING ERRCODE = '23514', CONSTRAINT = 'inventory_transfer_pair_required';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER inventory_transfer_pair_required
AFTER INSERT ON inventory_inventorytransfer
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION inventory_assert_transfer_pair();

CREATE OR REPLACE FUNCTION inventory_reject_movement_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Inventory movements are append-only; post a compensating movement.'
        USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER inventory_movement_append_only
BEFORE UPDATE OR DELETE ON inventory_inventorymovement
FOR EACH ROW EXECUTE FUNCTION inventory_reject_movement_mutation();

CREATE OR REPLACE FUNCTION inventory_guard_balance_write()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Inventory balance projections cannot be deleted.'
            USING ERRCODE = '55000';
    END IF;
    IF TG_OP = 'INSERT' AND (
        NEW.current_quantity <> 0 OR NEW.source_movement_version <> 0
    ) THEN
        RAISE EXCEPTION 'Inventory balance projections must start at zero.'
            USING ERRCODE = '55000';
    END IF;
    IF TG_OP = 'UPDATE' AND pg_trigger_depth() < 2 THEN
        RAISE EXCEPTION 'Inventory balances are derived from the movement ledger.'
            USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER inventory_balance_derived_only
BEFORE INSERT OR UPDATE OR DELETE ON inventory_inventorybalance
FOR EACH ROW EXECUTE FUNCTION inventory_guard_balance_write();

CREATE OR REPLACE FUNCTION inventory_apply_movement_to_balance()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    active_item boolean;
    unit_precision smallint;
    current_balance numeric(18,3);
    current_version bigint;
    next_balance numeric;
    transfer_item bigint;
    transfer_from bigint;
    transfer_to bigint;
    transfer_quantity numeric(18,3);
    transfer_actor bigint;
    transfer_record_date date;
    transfer_reason varchar(1000);
    transfer_actor_label varchar(200);
BEGIN
    IF NEW.kind = 'consumption' THEN
        PERFORM id
          FROM treatments_treatmentitem
         WHERE id = NEW.treatment_item_id
           AND status = 'completed'
           AND insurance_only = FALSE
         FOR SHARE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Treatment consumption requires a completed non-insurance-only treatment.'
                USING ERRCODE = '23514', CONSTRAINT = 'inventory_treatment_consumption_state_guard';
        END IF;
    END IF;

    SELECT i.is_active, u.decimal_places INTO active_item, unit_precision
      FROM inventory_inventoryitem i
      JOIN inventory_inventoryunit u ON u.id = i.unit_id
     WHERE i.id = NEW.item_id
     FOR NO KEY UPDATE OF i;

    IF NOT FOUND OR active_item IS NOT TRUE THEN
        RAISE EXCEPTION 'Inventory item is missing or inactive.'
            USING ERRCODE = '23503', CONSTRAINT = 'inventory_movement_active_item_guard';
    END IF;

    IF NEW.kind IN ('transfer_out', 'transfer_in') THEN
        SELECT item_id, from_warehouse_id, to_warehouse_id, quantity,
               actor_id, actor_label_snapshot, transfer_date, reason
          INTO transfer_item, transfer_from, transfer_to, transfer_quantity,
               transfer_actor, transfer_actor_label, transfer_record_date, transfer_reason
          FROM inventory_inventorytransfer
         WHERE id = NEW.transfer_id;
        IF NOT FOUND OR transfer_item <> NEW.item_id
           OR transfer_quantity <> NEW.quantity
           OR transfer_actor <> NEW.actor_id
           OR transfer_actor_label <> NEW.actor_label_snapshot
           OR transfer_record_date <> NEW.movement_date
           OR transfer_reason <> NEW.reason
           OR (NEW.kind = 'transfer_out' AND transfer_from <> NEW.warehouse_id)
           OR (NEW.kind = 'transfer_in' AND transfer_to <> NEW.warehouse_id) THEN
            RAISE EXCEPTION 'Inventory transfer movement does not match its transfer record.'
                USING ERRCODE = '23514', CONSTRAINT = 'inventory_transfer_movement_matches_guard';
        END IF;
    END IF;

    IF NEW.quantity <> trunc(NEW.quantity, unit_precision) THEN
        RAISE EXCEPTION 'Movement quantity exceeds the precision allowed by the inventory unit.'
            USING ERRCODE = '23514', CONSTRAINT = 'inventory_movement_unit_precision_guard';
    END IF;

    PERFORM id
      FROM inventory_inventorywarehouse
     WHERE id = NEW.warehouse_id AND is_active = TRUE
     FOR NO KEY UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Inventory warehouse is missing or inactive.'
            USING ERRCODE = '23503', CONSTRAINT = 'inventory_movement_active_warehouse_guard';
    END IF;

    SELECT current_quantity, source_movement_version
      INTO current_balance, current_version
      FROM inventory_inventorybalance
     WHERE item_id = NEW.item_id AND warehouse_id = NEW.warehouse_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Inventory balance projection is missing.'
            USING ERRCODE = '23503', CONSTRAINT = 'inventory_balance_projection_required';
    END IF;

    IF NEW.kind = 'opening' AND (
        current_version <> 0 OR EXISTS (
            SELECT 1 FROM inventory_inventorymovement
             WHERE item_id = NEW.item_id AND warehouse_id = NEW.warehouse_id
               AND id <> NEW.id
        )
    ) THEN
        RAISE EXCEPTION 'An item can have only one opening movement per warehouse.'
            USING ERRCODE = '23514', CONSTRAINT = 'inventory_opening_once_guard';
    END IF;

    next_balance := current_balance + NEW.signed_quantity;
    IF next_balance < 0 THEN
        RAISE EXCEPTION 'Inventory movement would make the stock balance negative.'
            USING ERRCODE = '23514', CONSTRAINT = 'inventory_balance_nonnegative_guard';
    END IF;
    IF next_balance > 999999999999999.999::numeric THEN
        RAISE EXCEPTION 'Inventory quantity exceeds the supported range.'
            USING ERRCODE = '23514', CONSTRAINT = 'inventory_balance_upper_bound_guard';
    END IF;

    UPDATE inventory_inventorybalance
       SET current_quantity = next_balance::numeric(18,3),
           source_movement_version = current_version + 1,
           updated_at = clock_timestamp()
     WHERE item_id = NEW.item_id AND warehouse_id = NEW.warehouse_id;
    RETURN NEW;
END;
$$;

CREATE TRIGGER inventory_movement_updates_balance
AFTER INSERT ON inventory_inventorymovement
FOR EACH ROW EXECUTE FUNCTION inventory_apply_movement_to_balance();
"""

REVERSE_INVENTORY_GUARDS_SQL = """
DROP TRIGGER IF EXISTS inventory_movement_updates_balance ON inventory_inventorymovement;
DROP TRIGGER IF EXISTS inventory_transfer_pair_required ON inventory_inventorytransfer;
DROP TRIGGER IF EXISTS inventory_item_unit_precision_guard ON inventory_inventoryitem;
DROP TRIGGER IF EXISTS inventory_transfer_append_only ON inventory_inventorytransfer;
DROP TRIGGER IF EXISTS inventory_balance_derived_only ON inventory_inventorybalance;
DROP TRIGGER IF EXISTS inventory_movement_append_only ON inventory_inventorymovement;
DROP FUNCTION IF EXISTS inventory_apply_movement_to_balance();
DROP FUNCTION IF EXISTS inventory_assert_transfer_pair();
DROP FUNCTION IF EXISTS inventory_guard_item_unit_change();
DROP FUNCTION IF EXISTS inventory_reject_transfer_mutation();
DROP FUNCTION IF EXISTS inventory_guard_balance_write();
DROP FUNCTION IF EXISTS inventory_reject_movement_mutation();
"""


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("identity", "0003_organization_permissions"),
        ("treatments", "0011_treatment_insurance_only_read_permission"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="InventoryUnit",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("code", models.CharField(max_length=32, unique=True)),
                ("name", models.CharField(max_length=80)),
                ("decimal_places", models.PositiveSmallIntegerField(default=3)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"ordering": ("code",)},
        ),
        migrations.CreateModel(
            name="InventoryWarehouse",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("code", models.CharField(max_length=32, unique=True)),
                ("name", models.CharField(max_length=120)),
                ("description", models.CharField(blank=True, default="", max_length=500)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_inventory_warehouses",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ("code",)},
        ),
        migrations.CreateModel(
            name="InventoryItem",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("code", models.CharField(max_length=80, unique=True)),
                ("name", models.CharField(max_length=200)),
                ("category_code", models.CharField(max_length=80)),
                ("category_label", models.CharField(blank=True, default="", max_length=120)),
                (
                    "reorder_threshold",
                    models.DecimalField(decimal_places=3, default=0, max_digits=18),
                ),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_inventory_items",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "unit",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="items",
                        to="inventory.inventoryunit",
                    ),
                ),
            ],
            options={"ordering": ("name", "pk")},
        ),
        migrations.CreateModel(
            name="InventoryBalance",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                (
                    "current_quantity",
                    models.DecimalField(decimal_places=3, default=0, max_digits=18),
                ),
                ("source_movement_version", models.PositiveBigIntegerField(default=0)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "item",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="balances",
                        to="inventory.inventoryitem",
                    ),
                ),
                (
                    "warehouse",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="balances",
                        to="inventory.inventorywarehouse",
                    ),
                ),
            ],
            options={"ordering": ("warehouse__code", "item__code")},
        ),
        migrations.CreateModel(
            name="InventoryTransfer",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("quantity", models.DecimalField(decimal_places=3, max_digits=18)),
                ("transfer_date", models.DateField()),
                ("reason", models.CharField(max_length=1000)),
                ("idempotency_key", models.UUIDField(unique=True)),
                ("actor_label_snapshot", models.CharField(max_length=200)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "actor",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="inventory_transfers",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "from_warehouse",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="outgoing_transfers",
                        to="inventory.inventorywarehouse",
                    ),
                ),
                (
                    "item",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="transfers",
                        to="inventory.inventoryitem",
                    ),
                ),
                (
                    "to_warehouse",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="incoming_transfers",
                        to="inventory.inventorywarehouse",
                    ),
                ),
            ],
            options={"ordering": ("-transfer_date", "-created_at", "-pk")},
        ),
        migrations.CreateModel(
            name="InventoryMovement",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                (
                    "kind",
                    models.CharField(
                        choices=[
                            ("opening", "Opening balance"),
                            ("inbound", "Inbound"),
                            ("outbound", "Outbound"),
                            ("consumption", "Treatment consumption"),
                            ("transfer_out", "Transfer out"),
                            ("transfer_in", "Transfer in"),
                        ],
                        max_length=16,
                    ),
                ),
                ("quantity", models.DecimalField(decimal_places=3, max_digits=18)),
                ("signed_quantity", models.DecimalField(decimal_places=3, max_digits=18)),
                ("movement_date", models.DateField()),
                ("reason", models.CharField(max_length=1000)),
                ("idempotency_key", models.UUIDField(unique=True)),
                ("actor_label_snapshot", models.CharField(max_length=200)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "actor",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="inventory_movements",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "item",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="movements",
                        to="inventory.inventoryitem",
                    ),
                ),
                (
                    "treatment_item",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="inventory_consumptions",
                        to="treatments.treatmentitem",
                    ),
                ),
                (
                    "transfer",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="movements",
                        to="inventory.inventorytransfer",
                    ),
                ),
                (
                    "warehouse",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="movements",
                        to="inventory.inventorywarehouse",
                    ),
                ),
            ],
            options={"ordering": ("-movement_date", "-created_at", "-pk")},
        ),
        migrations.AddConstraint(
            model_name="inventoryunit",
            constraint=models.CheckConstraint(
                condition=Q(decimal_places__gte=0, decimal_places__lte=3),
                name="inv_unit_decimal_places_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="inventoryitem",
            constraint=models.CheckConstraint(
                condition=Q(reorder_threshold__gte=0), name="inv_item_reorder_threshold_nonnegative"
            ),
        ),
        migrations.AddIndex(
            model_name="inventoryitem",
            index=models.Index(fields=["category_code", "name"], name="inv_item_category_name_idx"),
        ),
        migrations.AddIndex(
            model_name="inventoryitem",
            index=models.Index(fields=["is_active", "name"], name="inv_item_active_name_idx"),
        ),
        migrations.AddConstraint(
            model_name="inventorybalance",
            constraint=models.UniqueConstraint(
                fields=("item", "warehouse"), name="inv_balance_item_warehouse_uniq"
            ),
        ),
        migrations.AddConstraint(
            model_name="inventorybalance",
            constraint=models.CheckConstraint(
                condition=Q(current_quantity__gte=0), name="inv_balance_quantity_nonnegative"
            ),
        ),
        migrations.AddIndex(
            model_name="inventorybalance",
            index=models.Index(
                fields=["warehouse", "current_quantity"], name="inv_balance_wh_qty_idx"
            ),
        ),
        migrations.AddConstraint(
            model_name="inventorymovement",
            constraint=models.CheckConstraint(
                condition=Q(quantity__gt=0), name="inv_movement_quantity_positive"
            ),
        ),
        migrations.AddConstraint(
            model_name="inventorymovement",
            constraint=models.CheckConstraint(
                condition=(
                    Q(kind__in=["opening", "inbound", "transfer_in"], signed_quantity=F("quantity"))
                    | Q(
                        kind__in=["outbound", "consumption", "transfer_out"],
                        signed_quantity=-F("quantity"),
                    )
                ),
                name="inv_movement_signed_quantity_matches_kind",
            ),
        ),
        migrations.AddConstraint(
            model_name="inventorytransfer",
            constraint=models.CheckConstraint(
                condition=Q(quantity__gt=0), name="inv_transfer_quantity_positive"
            ),
        ),
        migrations.AddConstraint(
            model_name="inventorytransfer",
            constraint=models.CheckConstraint(
                condition=~Q(from_warehouse=F("to_warehouse")),
                name="inv_transfer_warehouses_distinct",
            ),
        ),
        migrations.AddConstraint(
            model_name="inventorymovement",
            constraint=models.CheckConstraint(
                condition=(
                    Q(kind="consumption", treatment_item__isnull=False)
                    | (~Q(kind="consumption") & Q(treatment_item__isnull=True))
                ),
                name="inv_movement_treatment_link_matches_kind",
            ),
        ),
        migrations.AddConstraint(
            model_name="inventorymovement",
            constraint=models.CheckConstraint(
                condition=(
                    Q(kind__in=["transfer_in", "transfer_out"], transfer__isnull=False)
                    | (~Q(kind__in=["transfer_in", "transfer_out"]) & Q(transfer__isnull=True))
                ),
                name="inv_movement_transfer_link_matches_kind",
            ),
        ),
        migrations.AddConstraint(
            model_name="inventorymovement",
            constraint=models.UniqueConstraint(
                fields=("transfer", "kind"),
                condition=Q(transfer__isnull=False),
                name="inv_transfer_movement_kind_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="inventorymovement",
            constraint=models.UniqueConstraint(
                fields=("item", "treatment_item"),
                condition=Q(treatment_item__isnull=False),
                name="inv_treatment_item_consumption_once",
            ),
        ),
        migrations.AddIndex(
            model_name="inventorymovement",
            index=models.Index(
                fields=["item", "-movement_date", "-created_at"], name="inv_move_item_date_idx"
            ),
        ),
        migrations.AddIndex(
            model_name="inventorymovement",
            index=models.Index(
                fields=["warehouse", "-movement_date", "-created_at"], name="inv_move_wh_date_idx"
            ),
        ),
        migrations.RunSQL(INVENTORY_GUARDS_SQL, REVERSE_INVENTORY_GUARDS_SQL),
        migrations.RunPython(add_permissions, remove_permissions),
    ]
