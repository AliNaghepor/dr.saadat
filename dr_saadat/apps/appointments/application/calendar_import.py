"""Offline import and validation for official annual Iranian calendar packages."""

import hashlib
import json
import re
from datetime import date, datetime, timedelta
from urllib.parse import urlparse

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from dr_saadat.apps.appointments.calendar import (
    format_jalali_date,
    jalali_year_range,
    parse_jalali_date,
)
from dr_saadat.apps.appointments.models import IranianCalendarDay, IranianCalendarPackage


class CalendarPackageValidationError(ValueError):
    """Raised when an annual calendar package is incomplete or inconsistent."""


def calendar_package_digest(payload: dict) -> str:
    canonical = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _required_text(value: object, field: str, max_length: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > max_length:
        raise CalendarPackageValidationError(f"{field} must be a non-empty string.")
    return value.strip()


def validate_calendar_package(payload: dict, expected_sha256: str) -> dict:
    if not isinstance(payload, dict):
        raise CalendarPackageValidationError("Package payload must be a JSON object.")

    allowed = {
        "schema_version",
        "jalali_year",
        "version",
        "source_name",
        "source_url",
        "published_at",
        "days",
    }
    if set(payload) - allowed:
        raise CalendarPackageValidationError("Package contains unsupported fields.")
    required = allowed - {"published_at"}
    if required - set(payload):
        raise CalendarPackageValidationError("Package is missing required fields.")
    if payload["schema_version"] != 1:
        raise CalendarPackageValidationError("Unsupported calendar package schema version.")

    year = payload["jalali_year"]
    if isinstance(year, bool) or not isinstance(year, int) or not 1206 <= year <= 1498:
        raise CalendarPackageValidationError("Jalali year must be between 1206 and 1498.")

    version = _required_text(payload["version"], "version", 50)
    if re.fullmatch(r"[A-Za-z0-9._-]+", version) is None:
        raise CalendarPackageValidationError("version contains unsupported characters.")
    source_name = _required_text(payload["source_name"], "source_name", 160)
    source_url = _required_text(payload["source_url"], "source_url", 500)
    parsed_url = urlparse(source_url)
    if parsed_url.scheme != "https" or parsed_url.hostname != "calendar.ut.ac.ir":
        raise CalendarPackageValidationError(
            "source_url must reference the official calendar.ut.ac.ir authority."
        )

    published_at = None
    if payload.get("published_at") is not None:
        if not isinstance(payload["published_at"], str):
            raise CalendarPackageValidationError("published_at must be an ISO datetime.")
        published_at = parse_datetime(payload["published_at"])
        if published_at is None or timezone.is_naive(published_at):
            raise CalendarPackageValidationError(
                "published_at must be an ISO datetime with timezone."
            )

    if not isinstance(expected_sha256, str) or re.fullmatch(
        r"[0-9a-fA-F]{64}", expected_sha256
    ) is None:
        raise CalendarPackageValidationError("sha256 must contain 64 hexadecimal characters.")
    actual_digest = calendar_package_digest(payload)
    if not hashlib.compare_digest(actual_digest, expected_sha256.lower()):
        raise CalendarPackageValidationError("Package SHA-256 checksum does not match.")

    days = payload["days"]
    if not isinstance(days, list):
        raise CalendarPackageValidationError("days must be a list.")
    start, end = jalali_year_range(year)
    expected_count = (end - start).days
    if len(days) != expected_count:
        raise CalendarPackageValidationError(
            f"Calendar year must contain exactly {expected_count} days."
        )

    validated_days = []
    occasion_count = 0
    for index, item in enumerate(days):
        if not isinstance(item, dict) or set(item) != {
            "jalali_date",
            "gregorian_date",
            "is_official_holiday",
            "occasions",
        }:
            raise CalendarPackageValidationError(f"days[{index}] has an invalid shape.")
        gregorian_value = item["gregorian_date"]
        jalali_value = item["jalali_date"]
        if not isinstance(gregorian_value, str):
            raise CalendarPackageValidationError(f"days[{index}].gregorian_date is invalid.")
        try:
            gregorian_date = date.fromisoformat(gregorian_value)
            converted_date = parse_jalali_date(jalali_value)
        except (TypeError, ValueError) as exc:
            raise CalendarPackageValidationError(f"days[{index}] has an invalid date.") from exc

        expected_date = start + timedelta(days=index)
        if gregorian_date != expected_date or converted_date != expected_date:
            raise CalendarPackageValidationError(
                f"days[{index}] does not match the canonical Jalali/Gregorian sequence."
            )
        if jalali_value != format_jalali_date(expected_date):
            raise CalendarPackageValidationError(
                f"days[{index}].jalali_date must use canonical YYYY-MM-DD format."
            )
        if not isinstance(item["is_official_holiday"], bool):
            raise CalendarPackageValidationError(
                f"days[{index}].is_official_holiday must be boolean."
            )

        occasions = item["occasions"]
        if not isinstance(occasions, list) or len(occasions) > 20:
            raise CalendarPackageValidationError(
                f"days[{index}].occasions must be a list of at most 20 entries."
            )
        clean_occasions = []
        for occasion_index, occasion in enumerate(occasions):
            if not isinstance(occasion, dict) or set(occasion) != {"title", "category"}:
                raise CalendarPackageValidationError(
                    f"days[{index}].occasions[{occasion_index}] has an invalid shape."
                )
            title = _required_text(occasion["title"], "occasion title", 200)
            category = _required_text(occasion["category"], "occasion category", 24)
            if category not in {"national", "religious", "international", "other"}:
                raise CalendarPackageValidationError("Unsupported occasion category.")
            clean_occasions.append({"title": title, "category": category})

        occasion_count += len(clean_occasions)
        validated_days.append(
            {
                "gregorian_date": gregorian_date,
                "jalali_date": jalali_value,
                "is_official_holiday": item["is_official_holiday"],
                "occasions": clean_occasions,
            }
        )

    return {
        "jalali_year": year,
        "version": version,
        "source_name": source_name,
        "source_url": source_url,
        "published_at": published_at,
        "payload_sha256": actual_digest,
        "days": validated_days,
        "day_count": expected_count,
        "occasion_count": occasion_count,
    }


@transaction.atomic
def import_calendar_package(payload: dict, expected_sha256: str) -> IranianCalendarPackage:
    validated = validate_calendar_package(payload, expected_sha256)
    if IranianCalendarPackage.objects.filter(
        jalali_year=validated["jalali_year"], version=validated["version"]
    ).exists():
        raise CalendarPackageValidationError("This calendar package version is already installed.")

    IranianCalendarPackage.objects.filter(
        jalali_year=validated["jalali_year"], is_active=True
    ).update(is_active=False)

    package = IranianCalendarPackage.objects.create(
        jalali_year=validated["jalali_year"],
        version=validated["version"],
        source_name=validated["source_name"],
        source_url=validated["source_url"],
        published_at=validated["published_at"],
        validated_at=timezone.now(),
        payload_sha256=validated["payload_sha256"],
        day_count=validated["day_count"],
        occasion_count=validated["occasion_count"],
        validation_status="validated",
        is_active=True,
    )
    IranianCalendarDay.objects.bulk_create(
        [
            IranianCalendarDay(package=package, **item)
            for item in validated["days"]
        ],
        batch_size=500,
    )
    return package
