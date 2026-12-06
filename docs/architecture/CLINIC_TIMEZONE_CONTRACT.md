# Clinic Timezone Contract

## Canonical storage

- Persist instants in PostgreSQL as timezone-aware UTC timestamps (USE_TZ=True).
- Keep date-only business concepts (appointment date, workday date, service date, birth date) as calendar dates; do not convert them to UTC timestamps.
- Keep wall-clock schedule values as local time values associated with a clinic date and the clinic's configured IANA timezone.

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

## Jalali calendar

Jalali dates are presentation/input values only. Convert them to Gregorian date values at the API boundary, then store and compare canonical Gregorian dates. A Jalali calendar conversion does not change the clinic timezone and must not shift a date through UTC.

## Scope of this implementation slice

This branch introduces the timezone resolver, request activation, strict wall-clock conversion, and clinic-local workday business-date/event-time handling. Remaining app-wide timestamp/date query audit and endpoint-specific serialization coverage must be completed before DR-02-09 is accepted.