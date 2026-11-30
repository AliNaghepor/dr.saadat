# APT-03/04 — Jalali calendar and signed Iranian holiday packages

## Date policy

- PostgreSQL `DateField` values remain Gregorian ISO dates. Existing appointment rows are never rewritten when a calendar package changes.
- API clients may keep sending `appointment_date: YYYY-MM-DD` (Gregorian) or send `appointment_date_jalali: YYYY/MM/DD`. Supplying both is rejected.
- Appointment reads return the canonical Gregorian `appointment_date` and the derived `appointment_date_jalali`.
- Jalali parsing normalizes Persian and Arabic-Indic digits. The supported input range is Jalali years 1200–1599; invalid month lengths and leap days are rejected.
- Calendar conversion is explicit: `GET /api/v1/calendar/convert/?date=1405/01/01&calendar=jalali`. No ambiguous auto-detection is performed.

## Signed package format

A package is a JSON object with exactly these top-level fields:

- `schema_version`: currently 1
- `release_sequence`: strictly increasing positive integer
- `version`: immutable release identifier
- `source`, `source_url`: provenance; source URL must use HTTPS
- `valid_from`, `valid_until`: Gregorian ISO dates
- `holidays`: 1–1000 entries with Gregorian `date`, `title`, and `kind`; different events may share a date, but duplicate date/title entries are rejected
- `signing_key_id`, `signature`: Ed25519 signer identity and base64 signature

The Ed25519 signature covers UTF-8 canonical JSON of every field except `signature`, including `signing_key_id`, serialized with sorted keys, compact separators, and preserved Unicode. Trusted raw 32-byte public keys are configured as a JSON object in `IRAN_CALENDAR_TRUSTED_KEYS`, keyed by signer ID. Private signing keys must remain outside the application and customer installation.

The installer verifies the signature, schema, provenance, validity range, duplicate entries, and monotonic release sequence before one atomic install-and-activate transaction. Old package and holiday rows are immutable at the PostgreSQL trigger layer. Activation changes only the active-package pointer. A package downgrade or reuse of a version/sequence is rejected.

No real holiday dataset is bundled in this change: it must be obtained from a verified official source and signed by the release authority before import. Test fixtures are explicitly synthetic and are not official dates.

## API

- `GET /api/v1/calendar/convert/?date=...&calendar=jalali|gregorian` — `calendar.read`
- `GET /api/v1/calendar/holidays/?year=1405` — `calendar.read`; optional `version` selects a historical package
- `GET /api/v1/calendar/package/` — `calendar.read`
- `POST /api/v1/calendar/admin/packages/` — `calendar.manage`; body is the signed package JSON

The holiday endpoint returns the active package by default, or an explicitly requested historical package version, within the requested Jalali year. It includes package provenance and SHA-256 digest, rejects years not fully covered by the selected package, and returns 404 if the package does not exist.

## Operations

Add the trusted public-key mapping to the service environment before installing a package. Package installation is an explicit authenticated administrative operation. No network fetch, background auto-update, private key, or database migration execution is performed by this code.
