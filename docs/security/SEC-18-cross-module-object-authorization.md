# DR-07-02 — Cross-module object authorization regression suite

## Scope and deployment model

This repository currently models one clinic per database installation. It does not implement multiple clinic tenants sharing one database, so a two-clinic isolation test would assert an architecture that does not exist. The suite instead tests authorization at the authenticated role/permission boundary and rejects unauthorised access before object lookup. Per-doctor ownership is also not a product rule: clinic-wide access is granted by explicit permissions, not by record creator identity.

## Changes in this task

- Extend the deny-by-default API permission matrix to appointment and finance list, detail, history, mutation, reversal, and report operations. All test references use syntactically valid UUIDs so a 403 demonstrates permission enforcement before an object lookup can disclose existence.
- Add an object-level appointment regression test proving that appointments.update does not implicitly grant appointments.read, and appointments.read does not implicitly grant appointments.update.
- Preserve existing patient and document boundary tests, including cross-patient document download rejection, source-specific document permissions, and patient primary-doctor assignment checks.

## Security assertions

- An authenticated user with no matching permission receives 403 on protected endpoints even when the path contains a valid-looking object UUID.
- Read and write capabilities remain independent; one must not imply the other.
- Patient medical data requires the confidential permission.
- Document metadata and download grants remain distinct; downloads also enforce the parent patient and source-specific permissions.
- Appointment mutation capabilities (update, cancel, reschedule, patient-link) remain independently permissioned.
- Finance operations remain separated into view, record/create, adjustment, reversal, and report capabilities.

## Explicit limitations

- No cross-clinic isolation assertion is possible until a multi-tenant database model and clinic-scoped querysets exist.
- No per-user/per-doctor ownership filter is introduced because it would conflict with the current single-clinic product access model.
- This is regression coverage, not a penetration-test certification. It does not replace runtime testing with two independently provisioned clinic installations, role review, or deployment security assessment.

## Local validation

Run:

```powershell
./scripts/test-backend.ps1 -PytestArgs @('tests/test_permission_matrix.py', 'dr_saadat/apps/appointments/tests/test_object_permissions.py', 'dr_saadat/apps/appointments/tests/test_api.py', 'dr_saadat/apps/patients/tests/test_api.py', 'dr_saadat/apps/documents/tests/test_api.py', 'dr_saadat/apps/finance/tests/test_cashbox_api.py', '-q')
./scripts/verify.ps1
./scripts/test-backend.ps1
```

No local test, lint, type-check, Docker, or CI execution is claimed by this change.
