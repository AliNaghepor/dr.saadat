# Workforce

The workforce bounded context owns doctor and operational staff profiles.

- Doctor profiles and active status are owned here. Patients store UUID references only and call workforce application contracts for validation and display data; they do not import workforce ORM models.
- Primary-doctor assignment history is owned by the patients context and is distinct from historical treating-doctor records.
- Staff profiles represent the clinic's operational directory. A staff member's `position_code` is an operational job classification, not an authentication role or permission.
- A staff profile may optionally link to one authentication user. Deleting that user preserves the staff profile and clears only the link.
- Staff lifecycle is represented by `active`, `inactive`, `on_leave`, and `terminated`; profiles are retained rather than deleted.
- Staff directory reads require `staff.directory.view`; creating or updating profiles requires `staff.directory.manage`. Mutations are audited.

## Staff directory API

- `GET /api/v1/staff/` — paginated list; optional `q`, `status`, and `position_code` filters.
- `POST /api/v1/staff/` — create a profile.
- `GET /api/v1/staff/{staff_id}/` — retrieve a profile.
- `PATCH /api/v1/staff/{staff_id}/` — update a profile.

Employment dates use ISO Gregorian dates in the API. An end date cannot precede a start date. National identifiers, compensation terms, shifts, and payroll are intentionally outside this directory contract.

## Staff compensation terms

- `StaffCompensationTerm` stores effective-dated compensation agreements separately from the staff directory profile; OPS-03 defines the contract only and does not calculate payroll.
- Supported staff pay models are fixed monthly, fixed plus overtime, hourly, and per shift. Doctor percentage commission is a separate doctor-compensation concern and is not a staff-member pay model.
- `base_amount_rial` stores the model's base amount/rate in integer IRR; zero is valid when explicitly agreed. `overtime_rate_rial` stores the independent hourly overtime amount for fixed-plus-overtime terms.
- Effective dates are inclusive. An explicit `effective_to` closes a term on that date. A null `effective_to` means the term remains effective until a later term for the same staff member starts; the later insert supersedes it without modifying historical rows. If no later term exists, it remains current.
- The database trigger serializes inserts by locking the staff row and rejects overlapping effective periods. A later open-ended term may supersede an earlier open-ended term while preserving append-only history; a bounded term cannot supersede an open-ended term because that would make the older agreement ambiguously resume after the bounded term ends.
- Terms are append-only: existing rows cannot be updated or deleted. Corrections and renewals are represented by new records.
- The permission codes `payroll.compensation.view` and `payroll.compensation.manage` are registered for the compensation read/create contract. API endpoints and payroll calculations remain separate follow-up work.
