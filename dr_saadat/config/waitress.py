"""Production Waitress entry point with graceful Windows console shutdown."""

from __future__ import annotations

import os
import signal
from collections.abc import Callable
from importlib import import_module
from typing import cast


def main() -> None:
    """Run Waitress and translate Windows Ctrl+Break into KeyboardInterrupt."""
    if os.name == "nt" and hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, signal.default_int_handler)

    waitress_runner = import_module("waitress.runner")
    run = cast(Callable[[], int], waitress_runner.run)
    raise SystemExit(run())


if __name__ == "__main__":
    main()
