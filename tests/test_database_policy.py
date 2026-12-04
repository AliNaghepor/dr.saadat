import os

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.db import InterfaceError, OperationalError, connection

from dr_saadat.apps.core.api.exceptions import api_exception_handler
from dr_saadat.config.settings import _database_config


VALID_DATABASE_URL = "postgresql://test_user:test_password@localhost:5433/clinic_db"


def test_database_config_applies_bounded_postgresql_timeouts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.delenv("DB_STATEMENT_TIMEOUT_MS", raising=False)
    monkeypatch.delenv("DB_LOCK_TIMEOUT_MS", raising=False)
    monkeypatch.delenv("DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS", raising=False)

    config = _database_config()
    options = config["OPTIONS"]

    assert options["connect_timeout"] == "5"
    assert options["options"] == (
        "-c statement_timeout=30000ms "
        "-c lock_timeout=5000ms "
        "-c idle_in_transaction_session_timeout=60000ms"
    )


def test_database_config_preserves_operator_libpq_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "DATABASE_URL",
        f"{VALID_DATABASE_URL}?options=-c%20application_name%3Ddr-saadat",
    )

    options = _database_config()["OPTIONS"]

    assert str(options["options"]).startswith("-c application_name=dr-saadat ")
    assert "statement_timeout=30000ms" in str(options["options"])


def test_database_config_accepts_explicit_timeout_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("DB_STATEMENT_TIMEOUT_MS", "45000")
    monkeypatch.setenv("DB_LOCK_TIMEOUT_MS", "2500")
    monkeypatch.setenv("DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS", "90000")

    options = _database_config()["OPTIONS"]

    assert "statement_timeout=45000ms" in str(options["options"])
    assert "lock_timeout=2500ms" in str(options["options"])
    assert "idle_in_transaction_session_timeout=90000ms" in str(options["options"])


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("DB_STATEMENT_TIMEOUT_MS", "-1"),
        ("DB_LOCK_TIMEOUT_MS", "invalid"),
        ("DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS", "-10"),
    ],
)
def test_database_config_rejects_invalid_timeout_values(
    monkeypatch: pytest.MonkeyPatch,
    variable: str,
    value: str,
) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv(variable, value)

    with pytest.raises(ImproperlyConfigured, match=variable):
        _database_config()


@pytest.mark.parametrize("error_type", [InterfaceError, OperationalError])
def test_database_connection_errors_return_sanitized_service_unavailable(
    error_type: type[Exception],
    caplog: pytest.LogCaptureFixture,
) -> None:
    sensitive_detail = "database host and connection secret must not leak"

    response = api_exception_handler(
        error_type(sensitive_detail),
        {"request": None, "view": None},
    )

    assert response.status_code == 503
    assert response.data == {
        "error": {
            "code": "SERVICE_UNAVAILABLE",
            "message": "The service is temporarily unavailable.",
            "details": [],
        }
    }
    assert sensitive_detail not in str(response.data)
    assert sensitive_detail not in caplog.text



@pytest.mark.django_db
def test_postgresql_session_enforces_configured_timeout_values() -> None:
    expected = (
        int(os.environ.get("DB_STATEMENT_TIMEOUT_MS", "30000")),
        int(os.environ.get("DB_LOCK_TIMEOUT_MS", "5000")),
        int(os.environ.get("DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS", "60000")),
    )

    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT
                (EXTRACT(EPOCH FROM current_setting('statement_timeout')::interval) * 1000)::bigint,
                (EXTRACT(EPOCH FROM current_setting('lock_timeout')::interval) * 1000)::bigint,
                (
                    EXTRACT(
                        EPOCH FROM current_setting('idle_in_transaction_session_timeout')::interval
                    ) * 1000
                )::bigint
            """
        )
        actual = cursor.fetchone()

    assert actual == expected
