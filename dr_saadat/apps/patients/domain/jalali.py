"""Dependency-free Jalali-to-Gregorian conversion for canonical date storage."""

from datetime import date


def jalali_to_gregorian(year: int, month: int, day: int) -> date:
    if year < 1200 or year > 1600 or month < 1 or month > 12:
        raise ValueError("Invalid Jalali date.")
    if day < 1 or day > (31 if month <= 6 else 30):
        raise ValueError("Invalid Jalali date.")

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
        next_year = jalali_to_gregorian(year + 1, 1, 1)
        if result == next_year:
            raise ValueError("Invalid Jalali leap day.")
    return result
