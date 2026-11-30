# Appointments bounded context

## Responsibility

The appointments module owns booking, the appointment lifecycle, follow-up state, and appointment history. It references patients and doctors by UUID and uses application-level contracts from those bounded contexts; it does not create cross-module ORM foreign keys.

## Consistency rules

- A doctor row is locked before checking and committing a booking. Requests for the same doctor therefore serialize before slot conflict detection.
- Time intervals use half-open semantics: `[start, end)`. Adjacent appointments are valid; intersecting intervals are rejected.
- Cancelled and rescheduled appointments do not reserve a slot.
- A patient cannot receive two active appointments at the exact same date and start time, even with different doctors.
- Appointment numbers are allocated from a singleton, row-locked sequence.
- Appointment status and follow-up status are separate state machines and have independent history rows.
- Audit events contain identifiers and scheduling metadata, not temporary patient contact data.

## Initial API

- `GET/POST /api/v1/appointments/`
- `GET/PATCH /api/v1/appointments/{appointment_id}/`
- `POST /api/v1/appointments/{appointment_id}/cancel/`
- `GET /api/v1/appointments/{appointment_id}/history/`

## Calendar policy

- Appointment and schedule-exception dates are stored as canonical Gregorian `DateField` values.
- Appointment create/update and schedule-exception APIs accept either Gregorian ISO dates or explicit Jalali date fields; responses expose both representations.
- Appointment list filtering accepts `date` (Gregorian) or `date_jalali` (Jalali), never both.
- The shared Jalali conversion rules live in `core.domain`; calendar holiday packages are immutable, signed, versioned data owned by the calendar app.
- Installing a newer holiday package changes only the active package pointer. Existing appointment dates are not rewritten.

## Deferred requirements

Official holiday enforcement in doctor booking rules, a verified production holiday dataset and signing authority, and rescheduling into a replacement appointment remain separate follow-up work. The current API does not fake rescheduling by changing a status value.
