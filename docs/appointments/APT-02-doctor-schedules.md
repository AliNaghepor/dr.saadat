# APT-02 — Doctor working hours and schedule exceptions

## Delivered scope

- One recurring weekly schedule per doctor for each weekday (Monday=0 through Sunday=6).
- A weekly schedule replacement must contain exactly one entry for all seven weekdays. Closed days have no working or break times.
- Working intervals must be same-day and increasing. Optional breaks must be fully inside the working interval and cannot overlap an appointment.
- Date-specific exceptions override the weekly rule for that doctor. An exception can close an otherwise working day or define replacement working and break times.
- A singleton installation policy controls whether appointments may be created outside configured working hours or on non-working days. The default is deny for both.
- The appointment duration default is configurable (1 minute by default; 1–480 minutes).
- Weekly schedule and exception changes use the same doctor row lock as booking, so a concurrent booking cannot race a schedule replacement.
- Policy updates are row-locked and booking reads the policy under a transaction lock.
- Schedule writes and policy changes are audited without patient data.

## API

- GET /api/v1/appointments/schedules/{doctor_id}/
- PUT /api/v1/appointments/schedules/{doctor_id}/ — replace all seven weekdays atomically.
- GET /api/v1/appointments/schedules/{doctor_id}/exceptions/
- POST /api/v1/appointments/schedules/{doctor_id}/exceptions/ — create or replace the date exception.
- DELETE /api/v1/appointments/schedules/{doctor_id}/exceptions/{exception_id}/
- GET /api/v1/appointments/scheduling-policy/
- PATCH /api/v1/appointments/scheduling-policy/

Permissions:
- appointments.schedule.read
- appointments.schedule.manage

## Booking behavior

- Missing weekly configuration rejects booking; the system does not silently assume that a doctor works all day.
- A date exception takes precedence over the recurring weekday.
- A booking must fit completely inside the effective working interval unless the installation policy explicitly permits outside-hours bookings.
- Break overlap remains prohibited even when outside-hours booking is enabled.
- A closed day is rejected unless the installation policy explicitly permits bookings on non-working days.
- These checks apply both to new bookings and to changes of date, time, or duration.
- Existing appointment dates are not rewritten when a schedule changes; schedule changes affect future booking validation only.

## Deferred

- Official Iranian holiday/occasion package ingestion, version/signature validation, offline calendar updates, and Jalali calendar aggregation are not included here; they are a separate calendar integration task.
- Rescheduling as a replacement appointment, reminders, and print views remain separate workflows.
- No migration has been run against any database. Local migration drift checks are required before merge.
