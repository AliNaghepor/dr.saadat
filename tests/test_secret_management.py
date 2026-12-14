from pathlib import Path

import pytest
from django.core.exceptions import ImproperlyConfigured

from dr_saadat.config.settings import (
    _allowed_hosts,
    _boolean,
    _positive_int,
    _required_secret_key,
    _secret_key_fallbacks,
    _validate_secret,
)

VALID_SECRET = "".join(
    (
        "xK9mP2vR7qW4nT8zB5cH1",
        "jL6sD3fG0aY9uE2iO7pA4",
        "kM8wN5Q7",
    )
)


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

    if value:
        assert value not in str(error.value)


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


def test_production_security_defaults_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DJANGO_DEBUG", raising=False)
    monkeypatch.delenv("DJANGO_ALLOWED_HOSTS", raising=False)
    monkeypatch.delenv("DJANGO_SECURE_SSL_REDIRECT", raising=False)
    monkeypatch.delenv("DJANGO_SECURE_HSTS_SECONDS", raising=False)

    debug = _boolean("DJANGO_DEBUG", False)

    assert debug is False
    assert _allowed_hosts(debug=debug) == ["127.0.0.1", "localhost"]
    assert _boolean("DJANGO_SECURE_SSL_REDIRECT", not debug) is True
    assert _positive_int("DJANGO_SECURE_HSTS_SECONDS", 31_536_000, allow_zero=True) == 31_536_000


def test_production_allowed_hosts_reject_wildcard(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "*")
    with pytest.raises(ImproperlyConfigured, match="cannot contain"):
        _allowed_hosts(debug=False)


def test_secret_files_are_excluded_from_git_and_docker_context() -> None:
    root = Path(__file__).resolve().parents[1]
    gitignore = (root / ".gitignore").read_text(encoding="utf-8")
    dockerignore = (root / ".dockerignore").read_text(encoding="utf-8")
    dockerfile = (root / "Dockerfile.dev").read_text(encoding="utf-8")

    for pattern in (
        ".env.*",
        "*.pem",
        "*.key",
        "*.p12",
        "*.pfx",
        "*.jks",
        "*.keystore",
        "*.secret",
        "*.credentials",
        "*.token",
        "secrets/",
        "credentials/",
    ):
        assert pattern in gitignore
        assert pattern in dockerignore
    assert "COPY . ." not in dockerfile
    assert "COPY .env" not in dockerfile
    assert "COPY dr_saadat ./dr_saadat" in dockerfile


def test_environment_examples_use_rejected_placeholders() -> None:
    root = Path(__file__).resolve().parents[1]
    production_example = (root / ".env.example").read_text(encoding="utf-8")
    docker_example = (root / ".env.docker.example").read_text(encoding="utf-8")

    assert "DJANGO_SECRET_KEY=replace-with-" in production_example
    assert "DJANGO_DEBUG=0" in production_example
    assert "DJANGO_SECURE_SSL_REDIRECT=true" in production_example
    assert "DJANGO_SECRET_KEY=GENERATE_WITH_dev-setup.ps1" in docker_example


def test_release_secret_scanner_covers_history_worktree_and_container_layers() -> None:
    root = Path(__file__).resolve().parents[1]
    scanner = (root / "scripts" / "scan-secrets.ps1").read_text(encoding="utf-8")
    config = (root / ".gitleaks.toml").read_text(encoding="utf-8")

    assert "gitleaks.Source git" in scanner
    assert "git ls-files --cached --others --exclude-standard" in scanner
    assert "gitleaks.Source dir" in scanner
    assert "$docker.Source save" in scanner
    assert 'Filter "layer.tar"' in scanner
    assert "useDefault = true" in config
