"""Verify and atomically install signed, offline Iranian calendar packages."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from datetime import date
from typing import Any
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from django.conf import settings
from django.db import connection, transaction

from dr_saadat.apps.calendar.models import (
    ActiveIranCalendarPackage,
    IranCalendarHoliday,
    IranCalendarPackage,
)
from dr_saadat.apps.core.domain.jalali import jalali_to_gregorian


class CalendarPackageError(Exception):
    """A signed calendar package is malformed, untrusted, or out of sequence."""


_PAYLOAD_KEYS = {
    "schema_version",
    "release_sequence",
    "version",
    "source",
    "source_url",
    "valid_from",
    "valid_until",
    "holidays",
}
_HOLIDAY_KINDS = {choice for choice, _ in IranCalendarHoliday.Kind.choices}


def canonical_package_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def _iso_date(value: Any, field: str) -> date:
    if not isinstance(value, str):
        raise CalendarPackageError(f"{field} must be an ISO Gregorian date.")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise CalendarPackageError(f"{field} must be an ISO Gregorian date.") from exc
    if parsed.isoformat() != value:
        raise CalendarPackageError(f"{field} must use YYYY-MM-DD format.")
    return parsed


def _validated_package(
    document: Any,
) -> tuple[dict[str, Any], list[dict[str, Any]], str, str]:
    if not isinstance(document, dict):
        raise CalendarPackageError("Package body must be a JSON object.")
    expected = _PAYLOAD_KEYS | {"signing_key_id", "signature"}
    if set(document) != expected:
        raise CalendarPackageError("Package fields do not match the supported schema.")

    payload = {key: document[key] for key in _PAYLOAD_KEYS}
    schema_version = payload["schema_version"]
    if (
        isinstance(schema_version, bool)
        or not isinstance(schema_version, int)
        or schema_version != 1
    ):
        raise CalendarPackageError("Unsupported calendar package schema version.")
    sequence = payload["release_sequence"]
    if (
        isinstance(sequence, bool)
        or not isinstance(sequence, int)
        or sequence < 1
        or sequence > 9_223_372_036_854_775_807
    ):
        raise CalendarPackageError("release_sequence must be a positive 64-bit integer.")
    version = payload["version"]
    if not isinstance(version, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", version
    ):
        raise CalendarPackageError("version has an invalid format.")
    source = payload["source"]
    if not isinstance(source, str) or not source.strip() or len(source) > 200:
        raise CalendarPackageError("source is required and must be at most 200 characters.")
    source_url = payload["source_url"]
    if (
        not isinstance(source_url, str)
        or not source_url
        or source_url != source_url.strip()
        or len(source_url) > 500
    ):
        raise CalendarPackageError("source_url is required.")
    try:
        parsed_url = urlsplit(source_url)
        port = parsed_url.port
    except ValueError as exc:
        raise CalendarPackageError("source_url is malformed.") from exc
    if (
        parsed_url.scheme != "https"
        or not parsed_url.hostname
        or parsed_url.username is not None
        or parsed_url.password is not None
        or parsed_url.query
        or parsed_url.fragment
        or (port is not None and not 1 <= port <= 65535)
    ):
        raise CalendarPackageError("source_url must be an HTTPS URL without credentials.")

    valid_from = _iso_date(payload["valid_from"], "valid_from")
    valid_until = _iso_date(payload["valid_until"], "valid_until")
    if valid_from > valid_until:
        raise CalendarPackageError("valid_from must not be after valid_until.")
    supported_start = jalali_to_gregorian(1200, 1, 1)
    supported_end = jalali_to_gregorian(1600, 1, 1)
    if valid_from < supported_start or valid_until >= supported_end:
        raise CalendarPackageError("Package dates are outside the supported Jalali calendar range.")

    raw_holidays = payload["holidays"]
    if not isinstance(raw_holidays, list) or not 1 <= len(raw_holidays) <= 1000:
        raise CalendarPackageError("holidays must contain between 1 and 1000 entries.")
    holidays: list[dict[str, Any]] = []
    seen_entries: set[tuple[date, str]] = set()
    for item in raw_holidays:
        if not isinstance(item, dict) or set(item) != {"date", "title", "kind"}:
            raise CalendarPackageError("Each holiday must contain date, title, and kind only.")
        holiday_date = _iso_date(item["date"], "holiday.date")
        title, kind = item["title"], item["kind"]
        if not valid_from <= holiday_date <= valid_until:
            raise CalendarPackageError("A holiday date is outside the package validity range.")
        if not isinstance(title, str) or not title.strip() or len(title) > 200:
            raise CalendarPackageError(
                "Holiday title is required and must be at most 200 characters."
            )
        if not isinstance(kind, str) or kind not in _HOLIDAY_KINDS:
            raise CalendarPackageError("Holiday kind is unsupported.")
        normalized_title = title.strip()
        entry_key = (holiday_date, normalized_title)
        if entry_key in seen_entries:
            raise CalendarPackageError("A package cannot contain duplicate holiday entries.")
        seen_entries.add(entry_key)
        holidays.append(
            {"date": holiday_date, "title": normalized_title, "kind": kind}
        )

    key_id, signature = document["signing_key_id"], document["signature"]
    if (
        not isinstance(key_id, str)
        or not key_id
        or key_id != key_id.strip()
        or len(key_id) > 100
    ):
        raise CalendarPackageError("signing_key_id is invalid.")
    if not isinstance(signature, str) or not signature or len(signature) > 128:
        raise CalendarPackageError("signature is invalid.")
    return payload, holidays, key_id, signature


def _verify_signature(payload: dict[str, Any], *, key_id: str, signature: str) -> str:
    trusted_keys = getattr(settings, "IRAN_CALENDAR_TRUSTED_KEYS", {})
    encoded_key = trusted_keys.get(key_id) if isinstance(trusted_keys, dict) else None
    if not isinstance(encoded_key, str):
        raise CalendarPackageError("The package signing key is not trusted.")
    signed_payload = {**payload, "signing_key_id": key_id}
    signed_bytes = canonical_package_bytes(signed_payload)
    try:
        public_bytes = base64.b64decode(encoded_key, validate=True)
        signature_bytes = base64.b64decode(signature, validate=True)
        if len(public_bytes) != 32 or len(signature_bytes) != 64:
            raise ValueError
        Ed25519PublicKey.from_public_bytes(public_bytes).verify(signature_bytes, signed_bytes)
    except (ValueError, InvalidSignature) as exc:
        raise CalendarPackageError("Calendar package signature verification failed.") from exc
    return hashlib.sha256(signed_bytes).hexdigest()


@transaction.atomic
def install_calendar_package(*, document: Any, actor: Any) -> IranCalendarPackage:
    payload, holidays, key_id, signature = _validated_package(document)
    digest = _verify_signature(payload, key_id=key_id, signature=signature)
    # Serialize first-install races too; the singleton pointer may not exist yet.
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [7_222_026_113_001])
    active = (
        ActiveIranCalendarPackage.objects.select_for_update()
        .select_related("package")
        .filter(pk=1)
        .first()
    )
    if active and payload["release_sequence"] <= active.package.release_sequence:
        raise CalendarPackageError("Calendar package sequence must be newer than the active package.")
    if IranCalendarPackage.objects.filter(
        version=payload["version"]
    ).exists() or IranCalendarPackage.objects.filter(
        release_sequence=payload["release_sequence"]
    ).exists():
        raise CalendarPackageError("Calendar package version or release sequence already exists.")

    package = IranCalendarPackage.objects.create(
        release_sequence=payload["release_sequence"],
        version=payload["version"],
        schema_version=payload["schema_version"],
        source=payload["source"].strip(),
        source_url=payload["source_url"],
        valid_from=date.fromisoformat(payload["valid_from"]),
        valid_until=date.fromisoformat(payload["valid_until"]),
        content_sha256=digest,
        signing_key_id=key_id,
        signature=signature,
        installed_by=actor,
    )
    IranCalendarHoliday.objects.bulk_create(
        [
            IranCalendarHoliday(
                package=package,
                date=item["date"],
                title=item["title"],
                kind=item["kind"],
            )
            for item in holidays
        ]
    )
    if active is None:
        ActiveIranCalendarPackage.objects.create(pk=1, package=package)
    else:
        active.package = package
        active.save(update_fields=["package", "activated_at"])
    return package
