"""Deterministic Jalali/Gregorian conversion aligned with the official UT table."""

import re
from datetime import date, timedelta

JALALI_MIN_YEAR = 1206
JALALI_MAX_YEAR = 1498
_BREAKS = (
    -61,
    9,
    38,
    199,
    426,
    686,
    756,
    818,
    1111,
    1181,
    1210,
    1635,
    2060,
    2097,
    2192,
    2262,
    2324,
    2394,
    2456,
    3178,
)
_DIGIT_TRANSLATION = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"
)
_DATE_PATTERN = re.compile(r"^(\d{4})([-/])(\d{1,2})\2(\d{1,2})$")


def _jalali_calculation(year: int) -> tuple[int, int, int]:
    if not 1204 <= year <= 1499:
        raise ValueError("Date is outside the supported Jalali conversion range.")

    gregorian_year = year + 621
    leap_jalali = -14
    previous_break = _BREAKS[0]
    jump = 0

    for current_break in _BREAKS[1:]:
        jump = current_break - previous_break
        if year < current_break:
            break
        leap_jalali += (jump // 33) * 8 + (jump % 33) // 4
        previous_break = current_break

    remaining = year - previous_break
    leap_jalali += (remaining // 33) * 8 + ((remaining % 33) + 3) // 4
    if jump % 33 == 4 and jump - remaining == 4:
        leap_jalali += 1

    leap_gregorian = gregorian_year // 4 - (
        ((gregorian_year // 100) + 1) * 3
    ) // 4 - 150
    march_day = 20 + leap_jalali - leap_gregorian
    adjusted_remaining = remaining
    if jump - remaining < 6:
        adjusted_remaining = (
            remaining - jump + ((jump + 4) // 33) * 33
        )
    leap = (((adjusted_remaining + 1) % 33) - 1) % 4
    if leap == -1:
        leap = 4
    return gregorian_year, march_day, leap


def is_jalali_leap_year(year: int) -> bool:
    """Return leap status using the official-calendar-aligned cycle."""
    if not JALALI_MIN_YEAR <= year <= JALALI_MAX_YEAR:
        raise ValueError(
            f"Jalali year must be between {JALALI_MIN_YEAR} and {JALALI_MAX_YEAR}."
        )
    return _jalali_calculation(year)[2] == 0


def jalali_to_gregorian(year: int, month: int, day: int) -> date:
    if not JALALI_MIN_YEAR <= year <= JALALI_MAX_YEAR:
        raise ValueError(
            f"Jalali year must be between {JALALI_MIN_YEAR} and {JALALI_MAX_YEAR}."
        )
    gregorian_year, march_day, leap = _jalali_calculation(year)
    if not 1 <= month <= 12:
        raise ValueError("Jalali month must be between 1 and 12.")

    if month <= 6:
        month_length = 31
        offset = (month - 1) * 31 + day - 1
    elif month <= 11:
        month_length = 30
        offset = 186 + (month - 7) * 30 + day - 1
    else:
        month_length = 30 if leap == 0 else 29
        offset = 336 + day - 1

    if not 1 <= day <= month_length:
        raise ValueError("Day is outside the selected Jalali month.")

    return date(gregorian_year, 3, march_day) + timedelta(days=offset)


def gregorian_to_jalali(value: date) -> tuple[int, int, int]:
    jalali_year = value.year - 621
    gregorian_year, march_day, _ = _jalali_calculation(jalali_year)
    new_year = date(gregorian_year, 3, march_day)
    if value < new_year:
        jalali_year -= 1
        gregorian_year, march_day, _ = _jalali_calculation(jalali_year)
        new_year = date(gregorian_year, 3, march_day)

    day_of_year = (value - new_year).days
    if day_of_year < 0:
        raise ValueError("Gregorian date is outside the supported Jalali range.")
    if day_of_year <= 185:
        month = day_of_year // 31 + 1
        day = day_of_year % 31 + 1
    else:
        day_of_year -= 186
        month = day_of_year // 30 + 7
        day = day_of_year % 30 + 1
    if not JALALI_MIN_YEAR <= jalali_year <= JALALI_MAX_YEAR:
        raise ValueError("Gregorian date is outside the supported Jalali range.")
    return jalali_year, month, day


def parse_jalali_date(value: str) -> date:
    if not isinstance(value, str):
        raise ValueError("Use Jalali date format YYYY-MM-DD.")
    normalized = value.translate(_DIGIT_TRANSLATION).strip()
    match = _DATE_PATTERN.fullmatch(normalized)
    if match is None:
        raise ValueError("Use Jalali date format YYYY-MM-DD.")
    year, month, day = int(match.group(1)), int(match.group(3)), int(match.group(4))
    return jalali_to_gregorian(year, month, day)


def format_jalali_date(value: date) -> str:
    year, month, day = gregorian_to_jalali(value)
    return f"{year:04d}-{month:02d}-{day:02d}"


def jalali_year_range(year: int) -> tuple[date, date]:
    start = jalali_to_gregorian(year, 1, 1)
    end = start + timedelta(days=366 if is_jalali_leap_year(year) else 365)
    return start, end


def jalali_month_range(year: int, month: int) -> tuple[date, date]:
    if not 1 <= month <= 12:
        raise ValueError("Jalali month must be between 1 and 12.")
    start = jalali_to_gregorian(year, month, 1)
    if month == 12:
        return start, jalali_year_range(year)[1]
    return start, jalali_to_gregorian(year, month + 1, 1)
