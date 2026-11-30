# APT-03/04 — Official Iranian calendar

## Canonical date policy

- PostgreSQL DateField values remain Gregorian. Existing appointment data and ISO appointment_date contracts do not change.
- API consumers may additionally send appointment_date_jalali (YYYY-MM-DD or YYYY/MM/DD; Persian and Arabic-Indic digits accepted) when creating or updating an appointment. Supplying both date fields is rejected.
- Appointment responses include appointment_date_jalali alongside the canonical Gregorian date. List filtering accepts date_jalali as an alternative to date.
- Conversion is deterministic and bounded to 1206–1498 AH. The year-start calculation is cross-checked against every entry in the official leap-year table published by the Calendar Center, Institute of Geophysics, University of Tehran. A CC0 text transcription of that table is kept under data/official-kabise-1206-1498.txt for regression tests.
- Official authority: https://calendar.ut.ac.ir

## Annual package format

```json
{
  "schema_version": 1,
  "jalali_year": 1405,
  "version": "2026.1",
  "source_name": "Calendar Center, Institute of Geophysics, University of Tehran",
  "source_url": "https://calendar.ut.ac.ir/documents/2139738/7092644/Calendar-1405.pdf",
  "published_at": "2026-03-20T10:00:00+03:30",
  "days": [
    {
      "jalali_date": "1405-01-01",
      "gregorian_date": "2026-03-21",
      "is_official_holiday": true,
      "occasions": [
        {"title": "Nowruz", "category": "national"}
      ]
    }
  ]
}
```

The real package must contain every day of the Jalali year, in chronological order. Each Jalali/Gregorian pair is independently recalculated; gaps, duplicates, invalid dates, unknown event categories, partial years, unsupported source hosts, and checksum mismatches are rejected before any write.

The sha256 value is the lowercase SHA-256 digest of the complete UTF-8 JSON payload serialized with sorted keys, ensure_ascii=False, and separators (',', ':'). It detects corruption and binds the imported payload to its recorded digest; it is not a digital signature. Import is restricted to appointments.calendar.manage and source URLs on calendar.ut.ac.ir.

## API

- GET /api/v1/appointments/calendar/?year=1405&month=1 — active validated month, source/version metadata, Gregorian/Jalali dates, weekday and official occasion flags.
- POST /api/v1/appointments/calendar/packages/ — import a complete offline package using {"payload": {...}, "sha256": "..."}.

Permissions:
- appointments.calendar.read
- appointments.calendar.manage

A successful import is atomic. The prior active version remains available as historical data but is deactivated only when the replacement package has passed all validation. The importer does not make outbound network requests. No annual holiday dataset is silently fabricated or seeded; an authorized operator must import the official published package.

## Deferred

- A signed publisher manifest / public-key signature is not implemented; SHA-256 is integrity checking, not publisher authentication.
- Automatic retrieval from the official website is intentionally excluded so deployments can update the calendar offline and review source material before activation.
