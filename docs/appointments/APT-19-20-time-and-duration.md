# APT-19/20 — Timezone boundaries and appointment duration decision

## Timezone and date boundary (APT-19)

- Appointment dates are Gregorian SQL `date` values, not UTC timestamps. A timezone conversion must never shift the persisted calendar date.
- Jalali conversion maps the calendar date itself to/from Gregorian; it does not apply a timezone offset.
- Queries for upcoming appointments compare the appointment date and start time against the current local date/time in the active Django timezone.
- Regression coverage fixes an instant at 00:15 in UTC+03:30 and verifies that a 00:10 appointment is past while a 00:30 appointment is upcoming on the same local date. It also verifies that Gregorian 2026-03-20 remains that date when converted to Jalali.

## Duration policy (APT-20)

**Decision: the default duration and minimum accepted duration are both one minute.**

- The scheduling policy defaults to `default_duration_minutes=1`.
- Appointment creation and replacement rescheduling accept durations from 1 through 480 minutes.
- Database constraints reject zero/negative durations.
- There is no five-minute minimum in the current API or database schema. Any interface that assumes a five-minute minimum must be corrected; the backend must not silently reject the explicitly requested one-minute default.
- A clinic can choose a larger configured default without changing the one-minute lower bound.
