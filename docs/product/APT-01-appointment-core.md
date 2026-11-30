# APT-01 — Appointment core

## Delivered scope

- Appointment records for existing patients or temporary visitors without prematurely creating a patient file.
- Server-generated appointment number and actor/timestamps.
- Independent appointment and follow-up statuses with append-only history.
- Explicit read/create/update/cancel permission codes.
- Doctor-level time conflict checks inside a database transaction, with a row lock on the doctor to serialize concurrent bookings.
- Exact duplicate patient/date/start-time rejection, including bookings with different doctors.
- Audit events without copying temporary contact details.

## Not included in this slice

- Doctor weekly working hours, inactive weekdays, holidays, or override settings.
- Calendar UI, Persian/Jalali calendar rendering, reminders, and print views.
- Rescheduling workflow that creates a replacement appointment.
- Treatment sessions and financial obligations.

## Verification

Local test and lint results are pending. No migrations have been executed against any database.
