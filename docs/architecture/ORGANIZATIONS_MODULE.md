# Organizations module

The organizations bounded context owns organization identity and contact metadata. Organization names are unique case-insensitively; non-empty codes are unique. Records are deactivated rather than deleted because patient assignment history references them with PROTECT.

Patient current assignment is a nullable Organization relation. Historical assignments have explicit effective periods. Changing a patient's organization closes the prior period and creates a new history row in the same transaction. The data migration converts existing free-text patient organization names into Organization records and preserves an initial history row.

## API

- GET/POST /api/v1/organizations/
- GET/PATCH /api/v1/organizations/{organization_id}/
- GET /api/v1/patients/{patient_id}/organization-history/

Organization listing supports q, pagination and include_inactive; the default autocomplete result includes active organizations only. Reading requires patients.read; create/update requires organizations.manage.

Organization-level appointment, treatment and financial aggregates are deferred until those bounded contexts own the underlying records.
