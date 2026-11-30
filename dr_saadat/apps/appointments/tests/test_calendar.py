from datetime import date, timedelta
from pathlib import Path
import re

import pytest

from dr_saadat.apps.appointments.application.calendar_import import (
    CalendarPackageValidationError,
    calendar_package_digest,
    import_calendar_package,
)
from dr_saadat.apps.appointments.calendar import (
    format_jalali_date,
    gregorian_to_jalali,
    jalali_to_gregorian,
    jalali_year_range,
    parse_jalali_date,
)
from dr_saadat.apps.appointments.models import IranianCalendarDay, IranianCalendarPackage


def test_jalali_gregorian_conversion_and_persian_digits() -> None:
    assert jalali_to_gregorian(1405, 1, 1) == date(2026, 3, 21)
    assert gregorian_to_jalali(date(2026, 3, 21)) == (1405, 1, 1)
    assert parse_jalali_date("۱۴۰۵/۰۱/۰۱") == date(2026, 3, 21)
    assert format_jalali_date(date(2026, 3, 21)) == "1405-01-01"
    assert jalali_to_gregorian(1403, 12, 30) == date(2025, 3, 20)


def test_supported_range_includes_last_day_of_official_table() -> None:
    assert jalali_to_gregorian(1498, 12, 30) == date(2120, 3, 20)
    assert gregorian_to_jalali(date(2120, 3, 20)) == (1498, 12, 30)


def test_non_leap_jalali_year_rejects_day_30_of_esfand() -> None:
    with pytest.raises(ValueError, match="outside"):
        jalali_to_gregorian(1404, 12, 30)


def test_conversion_matches_every_published_official_year_start() -> None:
    source = (
        Path(__file__).resolve().parents[1]
        / "data"
        / "official-kabise-1206-1498.txt"
    )
    lines = source.read_text(encoding="utf-8").splitlines()
    rows = [
        line.strip()
        for line in lines
        if re.fullmatch(r"\d{4}\*{0,2} \d{4}-\d{2}-\d{2}", line.strip())
    ]
    assert len(rows) == 293
    for row in rows:
        year_text, expected_text = row.split()
        assert jalali_to_gregorian(int(year_text[:4]), 1, 1) == date.fromisoformat(
            expected_text
        )


def _calendar_payload(year: int = 1405, version: str = "2026.1") -> dict:
    start, end = jalali_year_range(year)
    days = []
    current = start
    while current < end:
        jalali_year, jalali_month, jalali_day = gregorian_to_jalali(current)
        days.append(
            {
                "jalali_date": (
                    f"{jalali_year:04d}-{jalali_month:02d}-{jalali_day:02d}"
                ),
                "gregorian_date": current.isoformat(),
                "is_official_holiday": False,
                "occasions": [],
            }
        )
        current += timedelta(days=1)
    return {
        "schema_version": 1,
        "jalali_year": year,
        "version": version,
        "source_name": "Calendar Center, Institute of Geophysics, University of Tehran",
        "source_url": "https://calendar.ut.ac.ir/documents/2139738/7092644/Calendar-1405.pdf",
        "published_at": "2026-03-20T10:00:00+03:30",
        "days": days,
    }


@pytest.mark.django_db
def test_official_calendar_package_import_is_complete_and_versioned() -> None:
    payload = _calendar_payload()
    package = import_calendar_package(payload, calendar_package_digest(payload))

    assert package.is_active is True
    assert package.validation_status == "validated"
    assert package.day_count == 365
    assert package.days.count() == 365
    assert IranianCalendarDay.objects.filter(
        package=package, jalali_date="1405-01-01", gregorian_date=date(2026, 3, 21)
    ).exists()


@pytest.mark.django_db
def test_new_calendar_package_version_atomically_replaces_active_version() -> None:
    first_payload = _calendar_payload(version="2026.1")
    first = import_calendar_package(first_payload, calendar_package_digest(first_payload))

    second_payload = _calendar_payload(version="2026.2")
    second = import_calendar_package(second_payload, calendar_package_digest(second_payload))

    first.refresh_from_db()
    assert first.is_active is False
    assert second.is_active is True
    assert IranianCalendarPackage.objects.filter(
        jalali_year=1405, is_active=True
    ).count() == 1


@pytest.mark.django_db
def test_calendar_package_rejects_invalid_checksum_without_writing() -> None:
    payload = _calendar_payload()
    with pytest.raises(CalendarPackageValidationError, match="checksum"):
        import_calendar_package(payload, "0" * 64)
    assert IranianCalendarPackage.objects.count() == 0


@pytest.mark.django_db
def test_calendar_package_rejects_a_gap_or_wrong_date_even_with_valid_checksum() -> None:
    payload = _calendar_payload()
    payload["days"][0]["gregorian_date"] = "2026-03-22"
    with pytest.raises(CalendarPackageValidationError, match="canonical"):
        import_calendar_package(payload, calendar_package_digest(payload))
    assert IranianCalendarPackage.objects.count() == 0


def test_calendar_package_rejects_non_authoritative_source_host() -> None:
    from dr_saadat.apps.appointments.application.calendar_import import (
        validate_calendar_package,
    )

    payload = _calendar_payload()
    payload["source_url"] = "https://example.com/calendar.pdf"
    with pytest.raises(CalendarPackageValidationError, match="official"):
        validate_calendar_package(payload, calendar_package_digest(payload))
