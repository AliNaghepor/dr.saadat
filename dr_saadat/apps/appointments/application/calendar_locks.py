"""Transaction-scoped coordination for calendar reads and package activation."""

from django.db import connection

_ADVISORY_LOCK_NAMESPACE = 1146243409


def lock_calendar_year(year: int) -> None:
    """Serialize calendar package activation with bookings for the same Jalali year."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(%s::integer, %s::integer)",
            [_ADVISORY_LOCK_NAMESPACE, year],
        )
