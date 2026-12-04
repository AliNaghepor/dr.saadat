"""Production WSGI process startup and graceful-stop smoke tests."""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

import pytest


def test_waitress_serves_liveness_and_stops_on_control_signal() -> None:
    """Exercise the actual WSGI entry point in a child process."""
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]

    server_code = (
        "from waitress import serve\n"
        "from dr_saadat.config.wsgi import application\n"
        f"serve(application, host='127.0.0.1', port={port}, threads=2)\n"
    )
    environment = os.environ.copy()
    environment["DJANGO_SETTINGS_MODULE"] = "dr_saadat.config.test_settings"
    creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0

    process = subprocess.Popen(
        [sys.executable, "-c", server_code],
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=creation_flags,
    )

    ready = False
    try:
        for _ in range(100):
            if process.poll() is not None:
                break
            try:
                with urlopen(
                    f"http://127.0.0.1:{port}/api/v1/health/live/",
                    timeout=0.5,
                ) as response:
                    ready = response.status == 200
                if ready:
                    break
            except (OSError, URLError):
                time.sleep(0.1)
    finally:
        if process.poll() is None:
            stop_signal = signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGINT
            try:
                process.send_signal(stop_signal)
            except OSError:
                pass
        try:
            output, _ = process.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            output, _ = process.communicate()
            pytest.fail(
                "Waitress did not stop after the graceful control signal. "
                f"Process output: {(output or b'').decode(errors='replace')}"
            )

    output_text = (output or b"").decode(errors="replace")
    assert ready, f"Waitress did not serve the liveness endpoint. Process output: {output_text}"
    assert process.returncode == 0, output_text
