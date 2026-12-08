"""Long-running, host-only scheduled backup worker."""

from __future__ import annotations

import logging
import signal
import threading
from collections.abc import Callable
from typing import Any

from django.core.management.base import BaseCommand, CommandError

from dr_saadat.apps.backup.services import BackupOperationError, create_backup

LOGGER = logging.getLogger("dr_saadat.backup")


class Command(BaseCommand):
    help = "Run the host backup schedule; the first backup runs immediately."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--once",
            action="store_true",
            help="Create one backup and exit instead of running a recurring worker.",
        )
        parser.add_argument(
            "--interval-seconds",
            type=int,
            default=None,
            help="Override the configured interval between successful/failed attempts.",
        )

    def handle(self, *args: object, **options: Any) -> None:
        interval = int(
            options["interval_seconds"]
            if options["interval_seconds"] is not None
            else __import__("django.conf", fromlist=["settings"]).settings.BACKUP_SCHEDULE_INTERVAL_SECONDS
        )
        if interval < 60:
            raise CommandError("--interval-seconds must be at least 60.")

        if options["once"]:
            self._run_once()
            return

        stop_event = threading.Event()
        previous_handlers: dict[int, Any] = {}

        def request_stop(signum: int, frame: Any) -> None:
            del signum, frame
            stop_event.set()

        for signum in (signal.SIGINT, signal.SIGTERM):
            try:
                previous_handlers[signum] = signal.signal(signum, request_stop)
            except ValueError:
                # The command may run inside a management/test thread where Python
                # does not permit signal-handler changes.
                continue

        self.stdout.write(f"Encrypted backup worker started; interval={interval} seconds.")
        try:
            while not stop_event.is_set():
                try:
                    self._run_once()
                except CommandError:
                    # Failure is already logged with a safe reason code. Keep the
                    # worker alive and report the next attempt after the interval.
                    pass
                if stop_event.wait(interval):
                    break
        finally:
            for signum, handler in previous_handlers.items():
                signal.signal(signum, handler)
            self.stdout.write("Encrypted backup worker stopped.")

    @staticmethod
    def _run_once() -> None:
        try:
            result = create_backup()
        except BackupOperationError as exc:
            LOGGER.error(
                "backup.schedule.attempt_failed",
                extra={
                    "event_code": "backup.schedule.attempt_failed",
                    "reason_code": exc.reason_code,
                },
            )
            raise CommandError("Scheduled encrypted backup failed.") from None
        LOGGER.info(
            "backup.schedule.attempt_succeeded",
            extra={
                "event_code": "backup.schedule.attempt_succeeded",
                "backup_file": result.path.name,
                "backup_size_bytes": result.size_bytes,
                "document_count": result.document_count,
            },
        )
