"""Verify and atomically install offline Persian calendar packages."""
from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import re
import zipfile
import zlib
from datetime import date, datetime
from typing import Any
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from persiantools.jdatetime import JalaliDate

from dr_saadat.apps.appointments.application.calendar_locks import lock_calendar_year
from dr_saadat.apps.appointments.models import CalendarDay, CalendarPackage

MAX_PACKAGE_BYTES = 5 * 1024 * 1024
EXPECTED_FILES = {"manifest.json", "days.json", "manifest.sig"}
MANIFEST_FIELDS = {
    "schema_version",
    "calendar_year",
    "package_version",
    "source",
    "source_url",
    "published_at",
    "day_count",
    "event_count",
    "days_sha256",
    "key_id",
}
VERSION_PATTERN = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
ISO_DATE_PATTERN = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
JALALI_DATE_PATTERN = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


class CalendarPackageError(ValueError):
    """The uploaded calendar package is malformed or invalid."""


class CalendarSigningConfigurationError(RuntimeError):
    """No trusted package-signing public key is configured."""


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise CalendarPackageError("JSON objects must not contain duplicate keys.")
        result[key] = value
    return result


def _read_archive(upload: Any) -> tuple[bytes, bytes, bytes]:
    if upload.size > MAX_PACKAGE_BYTES:
        raise CalendarPackageError("Calendar package exceeds the 5 MiB limit.")
    try:
        upload.seek(0)
        with zipfile.ZipFile(io.BytesIO(upload.read())) as archive:
            entries = archive.infolist()
            names = [entry.filename for entry in entries]
            if len(names) != len(set(names)) or set(names) != EXPECTED_FILES:
                raise CalendarPackageError(
                    "Package must contain exactly manifest.json, days.json and manifest.sig."
                )
            if any(entry.is_dir() or entry.file_size > MAX_PACKAGE_BYTES for entry in entries):
                raise CalendarPackageError("Package contains an invalid or oversized entry.")
            if sum(entry.file_size for entry in entries) > MAX_PACKAGE_BYTES:
                raise CalendarPackageError("Uncompressed calendar package exceeds 5 MiB.")
            contents: list[bytes] = []
            for name in ("manifest.json", "days.json", "manifest.sig"):
                with archive.open(name) as entry:
                    content = entry.read(MAX_PACKAGE_BYTES + 1)
                    if len(content) > MAX_PACKAGE_BYTES or entry.read(1):
                        raise CalendarPackageError("Calendar package entry exceeds the size limit.")
                    contents.append(content)
            if sum(len(content) for content in contents) > MAX_PACKAGE_BYTES:
                raise CalendarPackageError("Uncompressed calendar package exceeds 5 MiB.")
            return contents[0], contents[1], contents[2]
    except (
        OSError,
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
        RuntimeError,
        EOFError,
        zlib.error,
    ) as exc:
        raise CalendarPackageError("Uploaded calendar package is not a valid ZIP archive.") from exc


def _json_object(raw: bytes, label: str) -> dict[str, Any]:
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    except CalendarPackageError:
        raise
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise CalendarPackageError(f"{label} must be valid UTF-8 JSON.") from exc
    if not isinstance(value, dict):
        raise CalendarPackageError(f"{label} must contain a JSON object.")
    return value


def _verify_signature(manifest_bytes: bytes, signature_bytes: bytes, key_id: str) -> None:
    keys = getattr(settings, "APPOINTMENT_CALENDAR_PUBLIC_KEYS", {})
    encoded_key = keys.get(key_id) if isinstance(keys, dict) else None
    if not isinstance(encoded_key, str):
        raise CalendarSigningConfigurationError(
            "No trusted public key is configured for this calendar package."
        )
    try:
        public_key = base64.b64decode(encoded_key, validate=True)
    except ValueError as exc:
        raise CalendarSigningConfigurationError(
            "The configured calendar public key is not valid Base64."
        ) from exc
    if len(public_key) != 32:
        raise CalendarSigningConfigurationError(
            "The configured calendar public key must decode to 32 bytes."
        )
    try:
        signature = base64.b64decode(signature_bytes.strip(), validate=True)
    except (ValueError, binascii.Error) as exc:
        raise CalendarPackageError("Calendar package signature is not valid Base64.") from exc
    if len(signature) != 64:
        raise CalendarPackageError("Calendar package signature has an invalid length.")
    try:
        Ed25519PublicKey.from_public_bytes(public_key).verify(signature, manifest_bytes)
    except InvalidSignature as exc:
        raise CalendarPackageError("Calendar package signature is invalid.") from exc
    except ValueError as exc:
        raise CalendarSigningConfigurationError(
            "The configured calendar public key is invalid."
        ) from exc


def _validate_manifest(
    manifest: dict[str, Any], days_bytes: bytes
) -> tuple[int, str, str, datetime]:
    if set(manifest) != MANIFEST_FIELDS:
        raise CalendarPackageError("Calendar manifest has unsupported or missing fields.")
    schema_version = manifest["schema_version"]
    if (
        not isinstance(schema_version, int)
        or isinstance(schema_version, bool)
        or schema_version != 1
    ):
        raise CalendarPackageError("Calendar manifest has an unsupported schema version.")
    for field in ("day_count", "event_count"):
        value = manifest[field]
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise CalendarPackageError(f"Manifest {field} must be a non-negative integer.")
    year, version = manifest["calendar_year"], manifest["package_version"]
    if not isinstance(year, int) or isinstance(year, bool) or not 1300 <= year <= 1500:
        raise CalendarPackageError("Calendar year must be between 1300 and 1500.")
    if (
        not isinstance(version, str)
        or len(version) > 40
        or not VERSION_PATTERN.fullmatch(version)
    ):
        raise CalendarPackageError("Package version must use MAJOR.MINOR.PATCH format.")
    if manifest["source"] != "tehran_university_calendar_center":
        raise CalendarPackageError("Calendar source is not an approved official source.")
    source_url = manifest["source_url"]
    try:
        parsed = urlsplit(source_url)
        hostname = parsed.hostname
        port = parsed.port
    except (AttributeError, TypeError, ValueError) as exc:
        raise CalendarPackageError("Official source URL is invalid.") from exc
    if (
        not isinstance(source_url, str)
        or len(source_url) > 500
        or parsed.scheme != "https"
        or hostname != "calendar.ut.ac.ir"
        or port not in (None, 443)
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise CalendarPackageError("Source URL must be an HTTPS calendar.ut.ac.ir URL.")
    try:
        published_at = datetime.fromisoformat(manifest["published_at"].replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise CalendarPackageError("published_at must be a timezone-aware ISO datetime.") from exc
    if timezone.is_naive(published_at):
        raise CalendarPackageError("published_at must include a timezone.")
    if (
        not isinstance(manifest["days_sha256"], str)
        or not re.fullmatch(r"[a-f0-9]{64}", manifest["days_sha256"])
        or manifest["days_sha256"] != hashlib.sha256(days_bytes).hexdigest()
    ):
        raise CalendarPackageError("Calendar day data checksum does not match the manifest.")
    key_id = manifest["key_id"]
    if (
        not isinstance(key_id, str)
        or not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", key_id)
    ):
        raise CalendarPackageError("Manifest key_id is invalid.")
    return year, version, source_url, published_at


def _validate_days(
    raw: bytes, *, year: int, expected_count: int, expected_events: int
) -> list[dict[str, Any]]:
    try:
        rows = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    except CalendarPackageError:
        raise
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise CalendarPackageError("days.json must be valid UTF-8 JSON.") from exc
    if not isinstance(rows, list) or len(rows) not in {365, 366} or expected_count != len(rows):
        raise CalendarPackageError("days.json must contain the complete calendar year.")
    first = JalaliDate(year, 1, 1).to_gregorian()
    last = JalaliDate(year + 1, 1, 1).to_gregorian()
    if (last - first).days != len(rows):
        raise CalendarPackageError("Calendar year day count is inconsistent with Jalali dates.")
    result: list[dict[str, Any]] = []
    event_count = 0
    for offset, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) != {
            "date", "jalali_date", "is_official_holiday", "events"
        }:
            raise CalendarPackageError("Each calendar day has an invalid structure.")
        try:
            if not isinstance(row["date"], str) or not ISO_DATE_PATTERN.fullmatch(row["date"]):
                raise ValueError
            gregorian = date.fromisoformat(row["date"])
            if (
                not isinstance(row["jalali_date"], str)
                or not JALALI_DATE_PATTERN.fullmatch(row["jalali_date"])
            ):
                raise ValueError
            parts = row["jalali_date"].split("-")
            if len(parts) != 3 or any(not part.isascii() or not part.isdigit() for part in parts):
                raise ValueError
            jy, jm, jd = (int(part) for part in parts)
            converted = JalaliDate.to_jalali(gregorian)
        except (TypeError, ValueError) as exc:
            raise CalendarPackageError("Calendar day contains an invalid date.") from exc
        if (
            gregorian != date.fromordinal(first.toordinal() + offset)
            or (jy, jm, jd) != (converted.year, converted.month, converted.day)
            or converted.year != year
        ):
            raise CalendarPackageError("Calendar days must be contiguous and match Jalali dates.")
        if not isinstance(row["is_official_holiday"], bool) or not isinstance(row["events"], list):
            raise CalendarPackageError("Holiday flag and events have invalid types.")
        events: list[dict[str, Any]] = []
        for event in row["events"]:
            if (
                not isinstance(event, dict)
                or set(event) != {"title", "category", "is_official_holiday"}
                or not isinstance(event["title"], str) or not event["title"].strip()
                or len(event["title"]) > 250
                or not isinstance(event["category"], str) or not event["category"].strip()
                or len(event["category"]) > 32
                or not isinstance(event["is_official_holiday"], bool)
            ):
                raise CalendarPackageError("Calendar event contains invalid fields.")
            events.append(
                {
                    "title": event["title"].strip(),
                    "category": event["category"],
                    "is_official_holiday": event["is_official_holiday"],
                }
            )
        if row["is_official_holiday"] != any(e["is_official_holiday"] for e in events):
            raise CalendarPackageError("Daily holiday flag must match its official holiday events.")
        event_count += len(events)
        result.append(
            {
                "date": gregorian,
                "jalali_year": jy,
                "jalali_month": jm,
                "jalali_day": jd,
                "is_official_holiday": row["is_official_holiday"],
                "events": events,
            }
        )
    if event_count != expected_events:
        raise CalendarPackageError("Manifest event_count does not match days.json.")
    return result


@transaction.atomic
def install_calendar_package(
    *, upload: Any, actor: Any
) -> tuple[CalendarPackage, dict[str, Any] | None]:
    manifest_bytes, days_bytes, signature = _read_archive(upload)
    manifest = _json_object(manifest_bytes, "manifest.json")
    year, version, source_url, published_at = _validate_manifest(manifest, days_bytes)
    _verify_signature(manifest_bytes, signature, manifest["key_id"])
    days = _validate_days(
        days_bytes,
        year=year,
        expected_count=manifest["day_count"],
        expected_events=manifest["event_count"],
    )
    lock_calendar_year(year)
    existing = CalendarPackage.objects.select_for_update().filter(calendar_year=year)
    active = existing.filter(is_active=True).first()
    before = (
        {
            "id": str(active.pk),
            "package_version": active.package_version,
            "content_sha256": active.content_sha256,
        }
        if active is not None
        else None
    )
    if existing.filter(package_version=version).exists():
        raise CalendarPackageError("This calendar package version is already installed.")
    if active and tuple(map(int, version.split("."))) <= tuple(
        map(int, active.package_version.split("."))
    ):
        raise CalendarPackageError("A calendar package cannot downgrade the active version.")
    existing.update(is_active=False)
    try:
        package = CalendarPackage.objects.create(
            calendar_year=year,
            package_version=version,
            source_name="University of Tehran Institute of Geophysics Calendar Center",
            source_url=source_url,
            published_at=published_at,
            day_count=len(days),
            event_count=manifest["event_count"],
            content_sha256=manifest["days_sha256"],
            signing_key_id=manifest["key_id"],
            is_active=True,
            validated_at=timezone.now(),
            imported_by=actor,
        )
        CalendarDay.objects.bulk_create(
            [CalendarDay(calendar_package=package, **item) for item in days], batch_size=500
        )
    except IntegrityError as exc:
        raise CalendarPackageError("Calendar package conflicts with an installed version.") from exc
    return package, before
