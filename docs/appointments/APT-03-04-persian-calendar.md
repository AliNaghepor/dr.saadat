# APT-03/04 — Persian calendar and offline holiday packages

## Date policy

- Appointment dates remain Gregorian `date` values in PostgreSQL. They are canonical and never rewritten when calendar data changes.
- Jalali conversion is performed only at the API boundary with the pinned `persiantools` implementation.
- Jalali inputs accept ASCII, Persian, or Arabic-Indic digits and are validated as actual dates. Invalid leap days are rejected.
- The API returns normalized Jalali and Gregorian canonical dates.

## API

- `GET /api/v1/appointments/calendar/convert/?jalali_date=1405-01-01`
- `GET /api/v1/appointments/calendar/convert/?gregorian_date=2026-03-21`
- `GET /api/v1/appointments/calendar/month/?year=1405&month=1`
- `GET /api/v1/appointments/calendar/packages/`
- `POST /api/v1/appointments/calendar/packages/import/` (multipart field: `package_file`)

Permissions: `appointments.calendar.read` and `appointments.calendar.manage`.

A month request returns an empty day list when no signed package for that Jalali year is installed; the API does not fabricate holidays.

## Signed offline package

The ZIP must contain exactly `manifest.json`, `days.json`, and `manifest.sig`. The detached Ed25519 signature is Base64 and signs the exact UTF-8 bytes of `manifest.json`. The manifest's `days_sha256` binds the exact `days.json` bytes.

The public key is selected by `key_id` from the installation setting `APPOINTMENT_CALENDAR_PUBLIC_KEYS`, a JSON object mapping key IDs to Base64-encoded 32-byte Ed25519 public keys. Private keys must never be present in the application, customer installation, or repository.

Manifest fields: `schema_version` (1), `calendar_year`, `package_version` (numeric MAJOR.MINOR.PATCH), `source` (`tehran_university_calendar_center`), `source_url` (HTTPS under `calendar.ut.ac.ir`), `published_at` (timezone-aware ISO-8601), `day_count`, `event_count`, `days_sha256`, and `key_id`.

Each day contains Gregorian ISO `date`, Jalali `jalali_date`, `is_official_holiday`, and `events`. Each event contains `title`, `category`, and `is_official_holiday`.

## Validation and activation

- ZIP entries are allowlisted; duplicate names, unexpected files, path tricks, and oversized archives are rejected without extracting files.
- Duplicate JSON keys, unsupported schema, untrusted key IDs, invalid signatures, checksum mismatches, unsupported source URLs, malformed events, missing/non-contiguous dates, incorrect Jalali conversions, and incorrect day/event counts are rejected.
- Only a strictly newer package version can replace the active package for a year. Previous versions remain stored; month reads expose only the active version.
- Installation and activation are atomic. A failed import leaves the previously active package untouched.
- PostgreSQL transaction-scoped advisory locks serialize booking checks and package activation for the same Jalali year, including the first package installation when no package row exists yet.
- Imports are audited with package metadata and checksum only, not appointment or patient data.
- The publisher signature proves integrity and trusted distribution by the configured publisher; it does not claim the University itself cryptographically signs its public PDF. The source URL and publication date preserve provenance for the curated official data.
- Official 1405 calendar source: https://calendar.ut.ac.ir/documents/2139738/7092644/Calendar-1405.pdf. This code change does not bundle or activate any calendar dataset.

## Booking enforcement

When an active package contains an official holiday for the requested Gregorian date, booking is denied by default even if the recurring weekly schedule says the doctor normally works that weekday. A date-specific working exception explicitly opens the holiday and its configured interval is enforced. The installation policy `allow_on_non_working_days` remains the explicit override for non-working dates. Without an installed calendar package, no holiday is inferred.

## Operational gate

Import remains unavailable until an installation has an explicitly provisioned trusted public key. Do not invent a production trust key in code. The key must be provisioned by the release/distribution process and the matching private key kept offline. Offline installations continue using the last successfully installed package.

No database migration has been run by this implementation.
