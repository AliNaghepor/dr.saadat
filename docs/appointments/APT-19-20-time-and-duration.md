# APT-19/20 — Timezone boundaries and appointment duration decision

## Timezone and date boundary (APT-19)

- Appointment dates are Gregorian SQL `date` values, not UTC timestamps. A timezone conversion must never shift the persisted calendar date.
- Jalali conversion maps the calendar date itself to/from Gregorian; it does not apply a timezone offset.
- Queries for upcoming appointments compare the appointment date and start time against the current local date/time in the active Django timezone.
- Regression coverage fixes an instant at 00:15 in UTC+03:30 and verifies that a 00:10 appointment is past while a 00:30 appointment is upcoming on the same local date. It also verifies that Gregorian 2026-03-20 remains that date when converted to Jalali.

## Duration policy (APT-20)

**Decision: the default duration and minimum accepted duration are both one minute.**

- The scheduling policy defaults to `default_duration_minutes=1`; clinics may configure a larger default without changing the minimum.
- The accepted duration range is **1–480 whole minutes** for appointment creation and replacement rescheduling.
- The API is authoritative for the clinic default. The API-driven create form leaves duration optional and omits the field when blank, so the configured scheduling policy is applied instead of a frontend hard-coded value.
- On replacement rescheduling, omitting duration preserves the original appointment duration.
- Appointment start times and doctor weekly/exception schedule boundaries use `HH:MM` minute precision. Seconds and fractional seconds are rejected by API serializers, model validators, and database constraints; browser time inputs use a 60-second step.
- Appointment intervals are half-open (`[start, end)`): a slot beginning exactly when the previous slot ends is allowed; any positive overlap is rejected.
- An appointment cannot extend beyond the selected calendar day. There is no five-minute minimum or five-minute slot grid.
