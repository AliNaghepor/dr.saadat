import pytest
from django.core.exceptions import ImproperlyConfigured

from dr_saadat.config.settings import (
    _required_secret_key,
    _secret_key_fallbacks,
    _validate_secret,
)

VALID_SECRET = "xK9mP2vR7qW4nT8zB5cH1jL6sD3fG0aY9uE2iO7pA4kM8wN5Q7"


def test_required_secret_key_accepts_a_strong_environment_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DJANGO_SECRET_KEY", VALID_SECRET)
    assert _required_secret_key() == VALID_SECRET


@pytest.mark.parametrize(
    "value",
    [
        "",
        "short",
        "replace-with-a-random-secret-of-at-least-50-characters",
        "a" * 64,
        "x" * 49 + " ",
        "x" * 49 + ",",
    ],
)
def test_secret_validation_rejects_missing_weak_or_placeholder_values(value: str) -> None:
    with pytest.raises(ImproperlyConfigured, match="low-diversity value") as error:
        _validate_secret(value, name="DJANGO_SECRET_KEY")

    if value:\n        assert value not in str(error.value)


def test_required_secret_key_rejects_missing_environment_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DJANGO_SECRET_KEY", raising=False)
    with pytest.raises(ImproperlyConfigured, match="DJANGO_SECRET_KEY"):
        _required_secret_key()


def test_secret_key_fallbacks_are_optional_and_ordered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DJANGO_SECRET_KEY_FALLBACKS", raising=False)
    assert _secret_key_fallbacks(VALID_SECRET) == []

    older_key = "aB3dE6gH9jK2mN5pQ8sT1vW4xY7zC0fG3hJ6kL9mP2rS5uV8X1"
    monkeypatch.setenv("DJANGO_SECRET_KEY_FALLBACKS", f"{older_key},{VALID_SECRET[::-1]}")
    assert _secret_key_fallbacks(VALID_SECRET) == [older_key, VALID_SECRET[::-1]]


def test_secret_key_fallbacks_reject_empty_entries_and_duplicates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    older_key = "aB3dE6gH9jK2mN5pQ8sT1vW4xY7zC0fG3hJ6kL9mP2rS5uV8X1"
    monkeypatch.setenv("DJANGO_SECRET_KEY_FALLBACKS", f"{older_key},")
    with pytest.raises(ImproperlyConfigured, match="without empty entries"):
        _secret_key_fallbacks(VALID_SECRET)

    monkeypatch.setenv("DJANGO_SECRET_KEY_FALLBACKS", f"{older_key},{older_key}")
    with pytest.raises(ImproperlyConfigured, match="unique keys"):
        _secret_key_fallbacks(VALID_SECRET)


def test_secret_key_fallbacks_reject_current_key_and_weak_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DJANGO_SECRET_KEY_FALLBACKS", VALID_SECRET)
    with pytest.raises(ImproperlyConfigured, match="different from DJANGO_SECRET_KEY"):
        _secret_key_fallbacks(VALID_SECRET)

    monkeypatch.setenv("DJANGO_SECRET_KEY_FALLBACKS", "weak")
    with pytest.raises(ImproperlyConfigured, match="low-diversity value"):
        _secret_key_fallbacks(VALID_SECRET)
