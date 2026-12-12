"""Isolated Django settings for the automated test suite."""

from __future__ import annotations

import re

from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F403
from .settings import DATABASES as _BASE_DATABASES
from .settings import MIDDLEWARE as _BASE_MIDDLEWARE
from .settings import _database_config


def _build_test_database_config(
    *,
    base_database_config: dict[str, object],
) -> dict[str, object]:
    """Build a dedicated Django test database configuration."""
    test_config = _database_config(url_env="TEST_DATABASE_URL")
    database_name = str(test_config["NAME"])

    if not re.search(r"(^|[_-])test($|[_-])", database_name, flags=re.IGNORECASE):
        raise ImproperlyConfigured(
            "TEST_DATABASE_URL database name must contain a distinct 'test' segment."
        )

    def target(config: dict[str, object]) -> tuple[str, str, str]:
        return (
            str(config.get("HOST") or "localhost").lower(),
            str(config.get("PORT") or "5432"),
            str(config["NAME"]),
        )

    if target(test_config) == target(base_database_config):
        raise ImproperlyConfigured(
            "TEST_DATABASE_URL must target a different database from DATABASE_URL."
        )

    isolated_name = f"test_{database_name}"
    if isolated_name == str(base_database_config["NAME"]):
        raise ImproperlyConfigured("The generated test database name conflicts with DATABASE_URL.")

    options = test_config.get("OPTIONS")
    if isinstance(options, dict):
        options.pop("pool", None)

    test_config["CONN_MAX_AGE"] = 0
    test_config["CONN_HEALTH_CHECKS"] = False
    test_config["TEST"] = {"NAME": isolated_name}
    return test_config


DATABASES = {
    "default": _build_test_database_config(
        base_database_config=_BASE_DATABASES["default"],
    )
}


# HTTP-only test server: production HTTPS enforcement is covered with explicit
# SecurityMiddleware tests in tests/test_security_policy.py.
SECURE_SSL_REDIRECT = False
SECURE_HSTS_SECONDS = 0


# Existing isolated domain tests cover business permissions independently.
# Dedicated license integration tests explicitly restore the production gate.
MIDDLEWARE = [
    item
    for item in _BASE_MIDDLEWARE
    if item != "dr_saadat.apps.clinic.license_middleware.LicenseGateMiddleware"
]
