from django.core.exceptions import ImproperlyConfigured

import pytest

from dr_saadat.config.settings import _database_config


def _set_database_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://clinic_user:encoded%40password@db.example.test:5433/clinic_db?sslmode=require",
    )
    monkeypatch.setenv("DB_POOL_MIN_SIZE", "1")
    monkeypatch.setenv("DB_POOL_MAX_SIZE", "5")
    monkeypatch.setenv("DB_POOL_TIMEOUT", "10")
    monkeypatch.setenv("DB_POOL_MAX_LIFETIME", "3600")


def test_database_config_uses_postgresql_and_bounded_psycopg_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_database_environment(monkeypatch)

    config = _database_config()

    assert config["ENGINE"] == "django.db.backends.postgresql"
    assert config["NAME"] == "clinic_db"
    assert config["USER"] == "clinic_user"
    assert config["PASSWORD"] == "encoded@password"
    assert config["HOST"] == "db.example.test"
    assert config["PORT"] == "5433"
    assert config["CONN_MAX_AGE"] == 0
    assert config["CONN_HEALTH_CHECKS"] is True

    options = config["OPTIONS"]
    assert isinstance(options, dict)
    assert options["sslmode"] == "require"
    assert options["connect_timeout"] == "5"
    assert options["pool"] == {
        "min_size": 1,
        "max_size": 5,
        "timeout": 10,
        "max_lifetime": 3600,
    }


def test_database_pool_configuration_cannot_be_overridden_by_url_query(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_database_environment(monkeypatch)
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://clinic_user:secret@localhost/clinic_db?pool=unbounded",
    )

    config = _database_config()
    options = config["OPTIONS"]

    assert isinstance(options, dict)
    assert options["pool"] == {
        "min_size": 1,
        "max_size": 5,
        "timeout": 10,
        "max_lifetime": 3600,
    }


def test_database_config_rejects_non_postgresql_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_database_environment(monkeypatch)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///clinic.sqlite3")

    with pytest.raises(ImproperlyConfigured, match="Only PostgreSQL"):
        _database_config()


def test_database_config_rejects_invalid_pool_integer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_database_environment(monkeypatch)
    monkeypatch.setenv("DB_POOL_MAX_SIZE", "many")

    with pytest.raises(ImproperlyConfigured, match="DB_POOL_MAX_SIZE must be an integer"):
        _database_config()


def test_database_config_rejects_max_pool_smaller_than_min_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_database_environment(monkeypatch)
    monkeypatch.setenv("DB_POOL_MIN_SIZE", "6")
    monkeypatch.setenv("DB_POOL_MAX_SIZE", "5")

    with pytest.raises(ImproperlyConfigured, match="cannot be smaller"):
        _database_config()


def test_database_config_rejects_negative_pool_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_database_environment(monkeypatch)
    monkeypatch.setenv("DB_POOL_TIMEOUT", "0")

    with pytest.raises(ImproperlyConfigured, match="DB_POOL_TIMEOUT must be greater than"):
        _database_config()
