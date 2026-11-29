"""PostgreSQL-backed checks for the Django migration graph and applied state."""

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


@pytest.mark.django_db
def test_migration_graph_has_no_conflicts() -> None:
    executor = MigrationExecutor(connection)

    assert executor.loader.detect_conflicts() == {}


@pytest.mark.django_db
def test_migration_history_is_consistent_and_fully_applied() -> None:
    executor = MigrationExecutor(connection)
    executor.loader.check_consistent_history(connection)

    leaf_nodes = executor.loader.graph.leaf_nodes()
    unapplied_plan = executor.migration_plan(leaf_nodes)

    assert unapplied_plan == []
