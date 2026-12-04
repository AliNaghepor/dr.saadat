"""Production Waitress entry point with graceful Windows console shutdown."""

from __future__ import annotations

import os
import signal
import sys

from waitress.runner import run


def main() -> None:
    """Run Waitress and translate Windows Ctrl+Break into KeyboardInterrupt."""
    if os.name == "nt" and hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, signal.default_int_handler)

    raise SystemExit(run())


if __name__ == "__main__":
    main()
