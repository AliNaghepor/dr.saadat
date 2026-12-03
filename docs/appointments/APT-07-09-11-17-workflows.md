# APT-07/09/11/17 — Appointment workflow extensions

## Temporary patient linking (APT-07)

- `POST /api/v1/appointments/{appointment_id}/link-patient/`
- Request: `patient_id`, optional `note`.
- Requires `appointments.patient.link` and `patients.read`.
- The target patient must exist. Patient records have no archive state.
- The appointment is locked in the same transaction as the doctor and patient references. A patient duplicate at the same date/time is rejected.
- The appointment's temporary fields are cleared only after an immutable `AppointmentHistory` row captures the original temporary details, target patient UUID, actor, time, and note.
- The operation never creates a patient record and never deletes the appointment or its prior status history.

## Editing and replacement rescheduling (APT-09)

- Ordinary `PATCH /api/v1/appointments/{appointment_id}/` is limited to reason, status, and follow-up fields. Date, time, duration, and doctor changes must use the replacement workflow.
- `POST /api/v1/appointments/{appointment_id}/reschedule/` creates a new appointment with a new UUID and appointment number, preserving the permanent patient or temporary-patient snapshot and carrying forward the reason unless replaced.
- The original appointment remains stored, changes to `rescheduled`, and points to its unique replacement. Its history receives a status transition with the supplied note; the replacement receives its own initial history.
- Only scheduled or confirmed appointments can be rescheduled, and an original can have only one replacement.
- Doctor rows are locked in deterministic UUID order, followed by patient and appointment rows. Slot overlap and weekly/date-specific schedule policy are checked before commit.
- Failed replacement creation leaves the original unchanged. Its old slot becomes available only after the transaction commits.
- Cancelled, attended, no-show, and rescheduled appointments cannot have their core details edited; follow-up history remains available.

## Follow-up notes (APT-11)

- `followup_note` may accompany a follow-up status change or be submitted by itself to append a note without changing the status.
- Each status change or non-empty note creates a new append-only `AppointmentHistory` row with old/new status, actor, timestamp, and note.
- A note-only event records the same old and new status, preserving the contact attempt without fabricating a status transition.

## Upcoming patient appointments (APT-17)

- `GET /api/v1/appointments/patients/{patient_id}/upcoming/`
- Requires `appointments.read` and `patients.read`; missing patients return 404.
- Returns only appointments whose local date/time is in the future and whose status is scheduled or confirmed. Past, cancelled, attended, no-show, and rescheduled originals are excluded; a replacement appointment appears normally.
- Results use the standard bounded pagination contract and include doctor summary data.
