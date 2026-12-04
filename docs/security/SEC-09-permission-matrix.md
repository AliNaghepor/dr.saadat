# SEC-09 — API permission matrix

Status: in progress. This matrix covers the API surface currently implemented on `main`; it is not a declaration that future modules are already protected.

## Enforcement contract

- Every protected endpoint requires an authenticated clinic account and its declared granular permission(s).
- Multiple required codes are ANDed. Explicit alternatives are ORed only where the view intentionally documents them.
- Unsupported HTTP methods remain unsupported; they must never become a way around permission checks.
- Object lookup must occur only after view-level permission enforcement. Object-level scope rules are tracked separately under SEC-10/SEC-11.
- Public exceptions are limited to liveness/readiness policy as documented, API schema/docs, CSRF bootstrap, and login.

## Implemented endpoint map

| Area | Route | Method | Required permission |
|---|---|---:|---|
| Identity | /api/v1/auth/csrf/ | GET | Public |
| Identity | /api/v1/auth/login/ | POST | Public + CSRF |
| Identity | /api/v1/auth/logout/ | POST | Authenticated |
| Identity | /api/v1/auth/me/ | GET | Authenticated |
| Identity | /api/v1/auth/permissions/ | GET | Authenticated |
| User admin | /api/v1/admin/identity/users/ | GET, POST | users.manage |
| User admin | /api/v1/admin/identity/users/{id}/ | GET, PATCH | users.manage |
| User admin | /api/v1/admin/identity/users/{id}/roles/ | PUT | roles.manage |
| User admin | /api/v1/admin/identity/users/{id}/password/ | POST | users.manage |
| User admin | /api/v1/admin/identity/users/{id}/{action}/ | POST | users.manage |
| Role admin | /api/v1/admin/identity/roles/ | GET, POST | roles.manage |
| Role admin | /api/v1/admin/identity/roles/{id}/ | GET, PATCH | roles.manage |
| Role admin | /api/v1/admin/identity/permissions/ | GET | roles.manage |
| Audit | /api/v1/admin/audit/events/ | GET | audit.read |
| Patients | /api/v1/patients/ | GET | patients.read |
| Patients | /api/v1/patients/ | POST | patients.create |
| Patients | /api/v1/patients/{uuid}/ | GET | patients.read |
| Patients | /api/v1/patients/{uuid}/ | PATCH | patients.read AND patients.update |
| Medical | /api/v1/patients/{uuid}/medical/ | GET | patients.read AND clinical.confidential.read |
| Medical | /api/v1/patients/{uuid}/medical/ | PUT | patients.read AND patients.update AND clinical.confidential.read |
| Patient options | /api/v1/patients/options/ | GET | patients.read |
| Patient options | /api/v1/patients/options/ | POST; /{id}/ PATCH | settings.manage |
| Patient history | /api/v1/patients/{uuid}/organization-history/ | GET | patients.read |
| Patient history | /api/v1/patients/{uuid}/primary-doctor-history/ | GET | patients.read AND doctors.read |
| Patient documents | /api/v1/patients/{uuid}/documents/ | GET | patients.read AND documents.read; source-specific read permission also applies |
| Patient documents | /api/v1/patients/{uuid}/documents/ | POST | patients.read AND documents.create; source-specific read permission also applies |
| Patient documents | /api/v1/patients/{uuid}/documents/{document_uuid}/download/ | GET | patients.read AND documents.download; source-specific read permission also applies |
| Organizations | /api/v1/organizations/ and /{id}/ | GET | patients.read OR patients.create OR organizations.manage; inactive records additionally require organizations.manage |
| Organizations | /api/v1/organizations/ | POST; /{id}/ PATCH | organizations.manage |
| Workforce | /api/v1/doctors/ and /{uuid}/ | GET | doctors.read OR workforce.manage; inactive records additionally require workforce.manage |
| Workforce | /api/v1/doctors/ | POST; /{uuid}/ PATCH | workforce.manage |

## Regression evidence

- Existing module tests cover selected positive and negative grants, clinical-data confidentiality, role delegation ceilings, audit restrictions, and doctor/organization management.
- `tests/test_permission_matrix.py` adds a deny-by-default regression for every currently implemented protected route and supported method, proving an authenticated account with no clinic permissions receives 403 before object lookup.
- This is a view-level matrix. Positive grant coverage, per-field clinical privacy, URL/body object-ID substitution, and intra-clinic record scope remain explicit follow-up checks; they are not silently considered complete.


## Finding SEC-09-A — role reactivation privilege escalation

The audit found that `RoleDetailView.patch` enforced the delegation ceiling only when `permission_ids` was supplied. A role manager who did not hold a role's permissions could therefore reactivate an inactive role and restore those permissions to every user assigned to it.

The fix now evaluates the role's resulting active state and effective permission set before saving. Reactivating an inactive role requires the actor to hold every permission that would become effective, just like explicitly replacing the permission set. A regression test verifies the request is rejected and the role remains inactive.

Status: fix implemented on `security/SEC-09-permission-matrix`; local verification pending.


## Patient document authorization

- A document is always owned by exactly one patient. Optional treatment-session and appointment source UUIDs are validated against that same patient.
- Listing filters out documents whose source-read permission the caller lacks. Download rechecks the patient and source permission on every request.
- Upload and download do not expose a public media URL or filesystem path. Downloads are attachment-only, private/no-store, and audited.
