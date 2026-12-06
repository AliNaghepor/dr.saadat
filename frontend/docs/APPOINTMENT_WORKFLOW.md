# Appointment workflow — frontend/API boundary

This document records the current API-mode appointment workflow and the contract boundaries that must remain explicit while DR-05-06 is implemented.

## Supported frontend operations

| Operation | Frontend contract | Notes |
| --- | --- | --- |
| List | `GET api/v1/appointments/?date=...&page=...&page_size=...` | The page follows pagination until all results for the selected date are loaded. |
| Create for a registered patient | `POST api/v1/appointments/` with `patient_id` | Exactly one patient source is sent. |
| Create for a temporary visitor | `POST api/v1/appointments/` with `temporary_patient_info` | The payload does not include `patient_id`. |
| Edit appointment details | `PATCH api/v1/appointments/{id}/` | Uses supported reason/status/follow-up fields only. |
| Cancel | `POST api/v1/appointments/{id}/cancel/` | Current endpoint accepts no request body. |
| Reschedule | `POST api/v1/appointments/{id}/reschedule/` | Uses the dedicated action and receives both the prior appointment and its replacement. |

## Conflict and failure behavior

- HTTP 409 is mapped to the explicit `conflict` request state and shown to the user.
- HTTP 403 is shown as a permission failure.
- HTTP 400/422 is shown as a validation failure.
- Unexpected failures remain visible as retryable errors where retry is supported.
- API mode must not silently fall back to mock/local appointment data.

## Permission boundaries

- `appointments.create`: show and submit the create workflow.
- `appointments.update`: edit reason, appointment status and follow-up status.
- `appointments.cancel`: show and invoke cancellation.
- `appointments.reschedule`: show and invoke rescheduling.
- `doctors.read` or `workforce.manage`: load doctors for appointment scheduling.
- `patients.read`: search and select a registered patient. Temporary-visitor registration remains a separate supported flow.

## Explicit backend contract gaps

1. **Cancellation reason:** the current cancel action is a body-less POST. The frontend must not send a guessed `reason`, `cancel_reason` or similar field. Persisted cancellation reasons require a backend contract and audit-history change before the UI can collect and submit them.
2. **Waitlist:** the API has no dedicated waitlist appointment status or waitlist workflow. `waiting_patient` is a follow-up status and must not be presented as a true waitlist state.
3. **Calendar/timezone dependencies:** complete Persian-calendar/holiday behavior depends on the calendar task and the clinic-timezone runtime contract. Do not mark the full DR-05-06 workflow complete while its declared prerequisite tasks remain unfinished.

## Focused local verification

Run from the `frontend` directory:

```powershell
npm run test:appointments
```

The focused suite covers the API payload/route contract, appointment-page permission gating, conflict display, and existing appointment-slot validation.
