# Clinic Timezone Contract

## Canonical timestamp storage

- Persist instants in PostgreSQL as timezone-aware UTC timestamps (USE_TZ=True).
- Date-only business concepts (appointment date, workday date, service date, birth date) remain calendar dates; never convert them to UTC timestamps or shift them through timezone conversion.
- Wall-clock schedule values remain local time values associated with a clinic date and the clinic's configured IANA timezone.
- A date-only value and a timestamp are different domain types. Do not infer a business date from a timestamp without an explicit clinic-timezone rule.

## Jalali calendar and persisted date representation

- This timezone contract does not independently decide the canonical persisted representation of Jalali business dates.
- The current target calendar package stores a Gregorian `DateField` together with the corresponding Jalali year/month/day components. The source rewrite decision documents propose canonical ASCII Jalali `YYYY-MM-DD` storage and a single pinned calendar arithmetic authority.
- This is a material source-to-target contract difference. Jalali must not be described as presentation-only, and no new conversion, schema migration, or dual-write behavior may be introduced until the calendar owner resolves the canonical representation and records the decision in the APT-04 calendar contract.
- Regardless of the persisted representation, conversion must be lossless, validated by one authoritative calendar engine, and must not apply timezone arithmetic to a date-only value.
- Official annual calendar data (holidays and occasions) is a separately versioned signed dataset; it is not interchangeable with calendar arithmetic or clinic-specific working-day policy. The 1405/1406 official-year conformance evidence remains part of APT-04 acceptance.

## Runtime timezone

- ClinicProfile.timezone is the authoritative IANA timezone for the installation.
- clinic.application.timezone.clinic_timezone() resolves that value for request handlers and background/application commands.
- If a clinic profile has not yet been provisioned, the application falls back to settings.TIME_ZONE (Asia/Tehran).
- ClinicTimezoneMiddleware activates the clinic timezone for the request lifetime so Django and DRF render aware datetimes in clinic-local time. The previous context timezone is restored after the response.
- Background tasks and application commands must call clinic_localdate() / clinic_localtime() explicitly; they must not depend on request middleware.

## DST policy

- Converting an aware UTC instant to clinic-local time is deterministic and supported.
- Converting a naive clinic wall-clock datetime to an instant must use clinic_make_aware().
- Nonexistent local times during a daylight-saving spring-forward gap are rejected.
- Ambiguous local times during a fall-back fold are rejected until the caller supplies an explicit disambiguation contract. The application must never silently select an offset.
- Any future disambiguation input must be explicit in the API contract (for example, an offset or fold choice); it must never be guessed from the client machine timezone.

## Scope of this implementation slice

This branch introduces the timezone resolver, request activation, strict wall-clock conversion, and clinic-local workday business-date/event-time handling. DR-02-09 cannot be accepted until the app-wide timestamp/date query audit, endpoint-specific serialization coverage, and the linked Jalali/date-only contract tests are complete. Official calendar dataset conformance and canonical Jalali storage decisions remain tracked under APT-04; this branch must not silently close those requirements.
