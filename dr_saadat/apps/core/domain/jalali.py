"""Canonical Jalali/Gregorian date conversion helpers.

Gregorian dates are the persisted representation. Jalali values are explicit
input/output representations and are never inferred from an ambiguous date.
"""

import re
from datetime import date

_PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def normalize_date_digits(value: str) -> str:
    return value.translate(_PERSIAN_DIGITS)


def jalali_to_gregorian(year: int, month: int, day: int) -> date:
    if year < 1200 or year > 1600 or month < 1 or month > 12:
        raise ValueError("Invalid Jalali date.")
    if day < 1 or day > (31 if month <= 6 else 30):
        raise ValueError("Invalid Jalali date.")
    if year == 1600 and month == 12 and day == 30:
        raise ValueError("Jalali year is outside the supported conversion range.")

    jy = year + 1595
    days = -355668 + 365 * jy + (jy // 33) * 8 + ((jy % 33 + 3) // 4) + day
    if month < 7:
        days += (month - 1) * 31
    else:
        days += (month - 7) * 30 + 186

    gy = 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        gy += 100 * ((days - 1) // 36524)
        days = (days - 1) % 36524
        if days >= 365:
            days += 1
    gy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        gy += (days - 1) // 365
        days = (days - 1) % 365
    gd = days + 1

    leap = gy % 4 == 0 and (gy % 100 != 0 or gy % 400 == 0)
    month_days = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    gm = 1
    while gm <= 12 and gd > month_days[gm - 1]:
        gd -= month_days[gm - 1]
        gm += 1
    if gm > 12:
        raise ValueError("Invalid Jalali date.")
    result = date(gy, gm, gd)

    if month == 12 and day == 30:
        if result == jalali_to_gregorian(year + 1, 1, 1):
            raise ValueError("Invalid Jalali leap day.")
    return result


def gregorian_to_jalali(value: date) -> tuple[int, int, int]:
    year = value.year - 621
    if year < 1200 or year > 1600:
        raise ValueError("Gregorian date is outside the supported Jalali conversion range.")
    start = jalali_to_gregorian(year, 1, 1)
    while value < start:
        year -= 1
        if year < 1200:
            raise ValueError("Gregorian date is outside the supported Jalali conversion range.")
        start = jalali_to_gregorian(year, 1, 1)
    if year > 1599:
        raise ValueError("Gregorian date is outside the supported Jalali conversion range.")
    next_start = jalali_to_gregorian(year + 1, 1, 1)
    while value >= next_start:
        year += 1
        start = next_start
        next_start = jalali_to_gregorian(year + 1, 1, 1)
    offset = (value - start).days
    if offset < 186:
        month, day = divmod(offset, 31)
        return year, month + 1, day + 1
    month, day = divmod(offset - 186, 30)
    return year, month + 7, day + 1


def parse_jalali_date(value: str) -> date:
    normalized = normalize_date_digits(value.strip()).replace("-", "/")
    if not re.fullmatch(r"\d{4}/\d{1,2}/\d{1,2}", normalized):
        raise ValueError("Use Jalali date format YYYY/MM/DD.")
    year, month, day = (int(part) for part in normalized.split("/"))
    if year > 1599:
        raise ValueError("Jalali year is outside the supported conversion range.")
    return jalali_to_gregorian(year, month, day)


def format_jalali_date(value: date) -> str:
    year, month, day = gregorian_to_jalali(value)
    return f"{year:04d}/{month:02d}/{day:02d}"
