"""Windows service entry point with machine-scoped DPAPI configuration."""

from __future__ import annotations

import ctypes
import json
import os
import signal
from ctypes import wintypes
from pathlib import Path
from typing import Any


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


def unprotect_machine_data(protected: bytes) -> bytes:
    """Decrypt a Windows DPAPI LocalMachine blob without writing plaintext to disk."""
    if os.name != "nt":
        raise RuntimeError("Windows DPAPI is available only on Windows.")

    # WinDLL/WinError/get_last_error are exposed by ctypes only on Windows;
    # getattr keeps cross-platform type checking valid while this path stays guarded above.
    win_dll = getattr(ctypes, "Win" + "DLL")
    crypt32 = win_dll("crypt32", use_last_error=True)
    kernel32 = win_dll("kernel32", use_last_error=True)
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(_DataBlob),
        wintypes.LPVOID,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    source_buffer = ctypes.create_string_buffer(protected)
    source = _DataBlob(
        len(protected),
        ctypes.cast(source_buffer, ctypes.POINTER(ctypes.c_byte)),
    )
    description = wintypes.LPWSTR()
    destination = _DataBlob()

    if not crypt32.CryptUnprotectData(
        ctypes.byref(source),
        ctypes.byref(description),
        None,
        None,
        None,
        0,
        ctypes.byref(destination),
    ):
        win_error = getattr(ctypes, "Win" + "Error")
        get_last_error = getattr(ctypes, "get_last" + "_error")
        raise win_error(get_last_error())

    try:
        return ctypes.string_at(destination.pbData, destination.cbData)
    finally:
        if destination.pbData:
            kernel32.LocalFree(ctypes.cast(destination.pbData, ctypes.c_void_p))
        if description:
            kernel32.LocalFree(ctypes.cast(description, ctypes.c_void_p))


def load_service_environment(secret_file: Path) -> dict[str, str]:
    """Load and validate the machine-protected environment mapping."""
    plaintext = unprotect_machine_data(secret_file.read_bytes())
    value: Any = json.loads(plaintext.decode("utf-8"))
    if not isinstance(value, dict) or not value:
        raise ValueError("Protected clinic service configuration must be a non-empty JSON object.")

    environment: dict[str, str] = {}
    for key, item in value.items():
        if (
            not isinstance(key, str)
            or not key
            or not key.replace("_", "").isalnum()
            or not isinstance(item, str)
            or not item
            or "\x00" in item
        ):
            raise ValueError("Protected clinic service configuration contains an invalid entry.")
        environment[key] = item

    required = {"DJANGO_SECRET_KEY", "DATABASE_URL", "DJANGO_DEBUG", "DJANGO_ALLOWED_HOSTS"}
    missing = required.difference(environment)
    if missing:
        raise ValueError("Protected clinic service configuration is missing required values.")
    return environment


def main() -> None:
    """Load DPAPI-protected settings and start the approved Waitress WSGI server."""
    if os.name != "nt":
        raise RuntimeError("The clinic Windows service entry point can run only on Windows.")

    secret_file = os.environ.get("DR_SAADAT_SECRETS_FILE", "")
    if not secret_file:
        raise RuntimeError("DR_SAADAT_SECRETS_FILE is required for the Windows API service.")

    environment = load_service_environment(Path(secret_file))
    # Trust licensing inputs only from the machine-protected service file.
    required_license_keys = {
        "DR_LICENSE_PUBLIC_KEYS",
        "DR_LICENSE_STATE_KEY",
        "DR_LICENSE_CLOCK_TOLERANCE_SECONDS",
        "DR_LICENSE_REVOCATION_MAX_SECONDS",
        "DR_LICENSE_ANCHOR_PATH",
        "DR_LICENSE_ACTIVATION_TOKEN",
        "DR_INITIAL_SETUP_TOKEN",
    }
    if required_license_keys.difference(environment):
        raise ValueError("Protected clinic service configuration is missing licensing values.")
    for name in tuple(os.environ):
        if name.startswith(("DR_LICENSE_", "DR_INITIAL_SETUP_")):
            del os.environ[name]
    os.environ.update(environment)

    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, signal.default_int_handler)

    from waitress.runner import run  # type: ignore[import-untyped]

    raw_api_port = environment.get("DR_SAADAT_API_PORT", "8000")
    try:
        api_port = int(raw_api_port)
    except (TypeError, ValueError) as exc:
        raise ValueError("Protected clinic API port must be an integer.") from exc
    if not 1 <= api_port <= 65535:
        raise ValueError("Protected clinic API port must be between 1 and 65535.")

    waitress_arguments = [
        "waitress",
        f"--listen=127.0.0.1:{api_port}",
        "--threads=4",
        "dr_saadat.config.wsgi:application",
    ]
    # waitress.runner.run captures sys.argv in its default argument at import time.
    # Pass the complete argument vector explicitly instead of relying on that default.
    raise SystemExit(run(waitress_arguments))


if __name__ == "__main__":
    main()
