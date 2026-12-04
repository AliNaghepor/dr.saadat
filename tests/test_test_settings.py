from django.core.exceptions import ImproperlyConfigured
import pytest

from dr_saadat.config.test_settings import _build_test_database_config

VALID_TEST_URL = "postgresql://test_user:test_password@localhost:5433/dr_saadat_test_local"


def test_test_database_config_uses_explicit_isolated_database_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TEST_DATABASE_URL", VALID_TEST_URL)

    config = _build_test_database_config(
        base_database_config={"HOST": "localhost", "PORT": "5433", "NAME": "clinic_production"}
    )

    assert config["ENGINE"] == "django.db.backends.postgresql"
    assert config["NAME"] == "dr_saadat_test_local"
    assert config["TEST"] == {"NAME": "test_dr_saadat_test_local"}


def test_test_database_config_rejects_missing_test_database_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)

    with pytest.raises(ImproperlyConfigured, match="TEST_DATABASE_URL"):
        _build_test_database_config(
            base_database_config={"HOST": "localhost", "PORT": "5433", "NAME": "clinic_production"}
        )


def test_test_database_config_rejects_database_without_test_segment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "TEST_DATABASE_URL",
        "postgresql://test_user:test_password@localhost:5433/clinic_production",
    )

    with pytest.raises(ImproperlyConfigured, match="test"):
        _build_test_database_config(
            base_database_config={"HOST": "localhost", "PORT": "5433", "NAME": "clinic_production"}
        )


def test_test_database_config_rejects_collision_with_base_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TEST_DATABASE_URL", VALID_TEST_URL)

    with pytest.raises(ImproperlyConfigured, match="different database"):
        _build_test_database_config(
            base_database_config={
                "HOST": "localhost",
                "PORT": "5433",
                "NAME": "dr_saadat_test_local",
            }
        )
