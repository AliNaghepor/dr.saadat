"""Shared fixtures and safety checks for the test suite."""

from __future__ import annotations

import pytest
from django.conf import settings
from rest_framework.test import APIClient


@pytest.fixture(scope="session", autouse=True)
def enforce_test_database_isolation() -> None:
    """Refuse to run tests unless Django has a dedicated test database name."""
    database = settings.DATABASES["default"]
    test_config = database.get("TEST")
    test_name = test_config.get("NAME") if isinstance(test_config, dict) else None

    if not isinstance(test_name, str) or not test_name.startswith("test_"):
        pytest.exit(
            "Unsafe test database configuration: expected a dedicated test_ database.",
            returncode=pytest.ExitCode.USAGE_ERROR,
        )


@pytest.fixture
def api_client() -> APIClient:
    """Provide a fresh DRF API client for each test."""
    return APIClient()
