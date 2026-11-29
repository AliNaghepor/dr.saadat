from django.core.exceptions import ImproperlyConfigured
import pytest

from dr_saadat.config.settings import _allowed_hosts, _boolean, _database_config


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


def test_database_config_rejects_malformed_port(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_database_environment(monkeypatch)
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost:not-a-port/clinic")

    with pytest.raises(ImproperlyConfigured, match="DATABASE_URL is malformed"):
        _database_config()


def test_database_config_rejects_invalid_connect_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_database_environment(monkeypatch)
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost/clinic?connect_timeout=0")

    with pytest.raises(ImproperlyConfigured, match="connect_timeout must be a positive integer"):
        _database_config()


def test_database_config_rejects_fragment_and_multiple_database_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_database_environment(monkeypatch)
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost/clinic/extra")

    with pytest.raises(ImproperlyConfigured, match="one database name and a host"):
        _database_config()

    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost/clinic#fragment")
    with pytest.raises(ImproperlyConfigured, match="must not contain a fragment"):
        _database_config()


@pytest.mark.parametrize("value", ["1", "true", "YES", "on"])
def test_boolean_accepts_true_values(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("DJANGO_DEBUG", value)
    assert _boolean("DJANGO_DEBUG", False) is True


@pytest.mark.parametrize("value", ["0", "false", "NO", "off"])
def test_boolean_accepts_false_values(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("DJANGO_DEBUG", value)
    assert _boolean("DJANGO_DEBUG", True) is False


def test_boolean_rejects_ambiguous_values(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DJANGO_DEBUG", "sometimes")
    with pytest.raises(ImproperlyConfigured, match="must be a boolean"):
        _boolean("DJANGO_DEBUG", False)


def test_allowed_hosts_rejects_empty_entries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "localhost,,clinic.example")
    with pytest.raises(ImproperlyConfigured, match="comma-separated host list"):
        _allowed_hosts(debug=False)


def test_allowed_hosts_rejects_urls_and_whitespace(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "https://clinic.example")
    with pytest.raises(ImproperlyConfigured, match="host names, not URLs"):
        _allowed_hosts(debug=False)

    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "clinic .example")
    with pytest.raises(ImproperlyConfigured, match="cannot contain whitespace"):
        _allowed_hosts(debug=False)


def test_allowed_hosts_rejects_wildcard_outside_debug(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "*")
    with pytest.raises(ImproperlyConfigured, match="cannot contain '\\*'"):
        _allowed_hosts(debug=False)


def test_allowed_hosts_deduplicates_and_allows_debug_wildcard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "localhost, localhost, *")
    assert _allowed_hosts(debug=True) == ["localhost", "*"]
