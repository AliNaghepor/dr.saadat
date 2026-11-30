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

## Deferred requirements

Doctor working hours, inactive weekdays, clinic holidays, calendar package integration, and configurable exceptions are deliberately deferred until their configuration models and policy are implemented. Rescheduling into a replacement appointment is also a separate workflow; the current API does not fake it by changing a status value.
