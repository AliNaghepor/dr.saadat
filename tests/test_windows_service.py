from __future__ import annotations

import os

import pytest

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
