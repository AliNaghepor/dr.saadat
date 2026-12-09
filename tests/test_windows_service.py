from __future__ import annotations

import os
import sys
from types import ModuleType

import pytest

from dr_saadat.config import windows_service
from dr_saadat.config.windows_service import load_service_environment, unprotect_machine_data


@pytest.mark.skipif(os.name == "nt", reason="This test covers the non-Windows guard.")
def test_dpapi_decryption_fails_closed_outside_windows() -> None:
    with pytest.raises(RuntimeError, match="only on Windows"):
        unprotect_machine_data(b"not-a-dpapi-blob")


@pytest.mark.skipif(os.name == "nt", reason="This test covers the non-Windows guard.")
def test_service_environment_does_not_read_plaintext_configuration(tmp_path) -> None:
    secret_file = tmp_path / "secrets.dpapi"
    secret_file.write_text('{"DJANGO_SECRET_KEY":"plaintext"}', encoding="utf-8")

    with pytest.raises(RuntimeError, match="only on Windows"):
        load_service_environment(secret_file)


def test_windows_service_passes_explicit_waitress_arguments(monkeypatch) -> None:
    captured: dict[str, list[str]] = {}

    def fake_run(arguments: list[str]) -> int:
        captured["arguments"] = arguments
        return 0

    waitress_package = ModuleType("waitress")
    waitress_package.__path__ = []  # type: ignore[attr-defined]
    waitress_runner = ModuleType("waitress.runner")
    waitress_runner.run = fake_run  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "waitress", waitress_package)
    monkeypatch.setitem(sys.modules, "waitress.runner", waitress_runner)
    monkeypatch.setattr(windows_service.os, "name", "nt")
    monkeypatch.setattr(windows_service, "Path", lambda value: value)
    monkeypatch.setattr(
        windows_service.os,
        "environ",
        {"DR_SAADAT_SECRETS_FILE": "C:/protected/api-service.dpapi"},
    )
    monkeypatch.setattr(
        windows_service,
        "load_service_environment",
        lambda _path: {
            "DJANGO_SECRET_KEY": "test-key",
            "DATABASE_URL": "postgresql://test",
            "DJANGO_DEBUG": "false",
            "DJANGO_ALLOWED_HOSTS": "127.0.0.1",
            "DR_LICENSE_PUBLIC_KEYS": "test",
            "DR_LICENSE_STATE_KEY": "test",
            "DR_LICENSE_CLOCK_TOLERANCE_SECONDS": "0",
            "DR_LICENSE_REVOCATION_MAX_SECONDS": "31536000",
            "DR_LICENSE_ANCHOR_PATH": "C:/protected/anchor.json",
            "DR_LICENSE_ACTIVATION_TOKEN": "test",
            "DR_INITIAL_SETUP_TOKEN": "test",
            "DR_SAADAT_API_PORT": "15432",
        },
    )

    with pytest.raises(SystemExit) as exit_info:
        windows_service.main()

    assert exit_info.value.code == 0
    assert captured["arguments"] == [
        "waitress",
        "--listen=127.0.0.1:15432",
        "--threads=4",
        "dr_saadat.config.wsgi:application",
    ]


def test_windows_service_rejects_invalid_api_port_before_starting_waitress(monkeypatch) -> None:
    monkeypatch.setattr(windows_service.os, "name", "nt")
    monkeypatch.setattr(windows_service, "Path", lambda value: value)
    monkeypatch.setattr(
        windows_service.os,
        "environ",
        {"DR_SAADAT_SECRETS_FILE": "C:/protected/api-service.dpapi"},
    )
    monkeypatch.setattr(
        windows_service,
        "load_service_environment",
        lambda _path: {
            "DJANGO_SECRET_KEY": "test-key",
            "DATABASE_URL": "postgresql://test",
            "DJANGO_DEBUG": "false",
            "DJANGO_ALLOWED_HOSTS": "127.0.0.1",
            "DR_LICENSE_PUBLIC_KEYS": "test",
            "DR_LICENSE_STATE_KEY": "test",
            "DR_LICENSE_CLOCK_TOLERANCE_SECONDS": "0",
            "DR_LICENSE_REVOCATION_MAX_SECONDS": "31536000",
            "DR_LICENSE_ANCHOR_PATH": "C:/protected/anchor.json",
            "DR_LICENSE_ACTIVATION_TOKEN": "test",
            "DR_INITIAL_SETUP_TOKEN": "test",
            "DR_SAADAT_API_PORT": "not-a-port",
        },
    )

    with pytest.raises(ValueError, match="must be an integer"):
        windows_service.main()


def test_windows_service_rejects_unprotected_license_environment(monkeypatch) -> None:
    monkeypatch.setattr(windows_service.os, "name", "nt")
    monkeypatch.setattr(windows_service, "Path", lambda value: value)
    monkeypatch.setattr(
        windows_service.os,
        "environ",
        {
            "DR_SAADAT_SECRETS_FILE": "C:/protected/api-service.dpapi",
            "DR_LICENSE_ANCHOR_PATH": "C:/untrusted/anchor.json",
        },
    )
    monkeypatch.setattr(
        windows_service,
        "load_service_environment",
        lambda _path: {
            "DJANGO_SECRET_KEY": "test",
            "DATABASE_URL": "postgresql://test",
            "DJANGO_DEBUG": "false",
            "DJANGO_ALLOWED_HOSTS": "127.0.0.1",
        },
    )
    with pytest.raises(ValueError, match="missing licensing values"):
        windows_service.main()
