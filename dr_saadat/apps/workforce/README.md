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
