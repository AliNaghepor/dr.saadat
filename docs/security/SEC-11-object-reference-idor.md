# SEC-11 — Object-reference and IDOR audit

Status: focused regression coverage added on branch; local verification pending.

## Scope

Review the current API object identifiers and client-controlled references across Patients, Organizations, Workforce, Identity administration, and Audit. This installation is single-clinic per database; this task does not introduce multi-tenant isolation or assume per-doctor patient ownership.

## Reviewed enforcement

- Patient path UUIDs are resolved through the shared patient visibility queryset for detail, medical, and patient-history endpoints; archived access is handled separately by SEC-10.
- Patient organization references use a queryset restricted to active organizations.
- Patient primary-doctor references must resolve to an active doctor. Assignment and reassignment additionally require `patients.assign_primary_doctor`; the history service locks and rechecks the active doctor before writing.
- Organization, doctor, user, role, and patient-option detail/update routes require their corresponding management permissions.
- Role assignment and role permission serializers reject nonexistent or inactive referenced IDs; delegation is separately bounded by the actor's effective permissions.
- Audit event access is permission-gated by `audit.read`.

## Regression coverage added

- A user with `patients.create` but without `patients.assign_primary_doctor` cannot create a patient while assigning a doctor; the transaction must leave no patient behind.
- A user with `patients.read` and `patients.update` but without `patients.assign_primary_doctor` cannot reassign an existing patient's primary doctor; neither the patient reference nor its history may change.

## Current conclusion

The reviewed reference-validation and permission gates are present in the current implementation. No additional confirmed IDOR bypass was established in this pass. The new tests pin the sensitive primary-doctor assignment boundary so it cannot regress silently.

## Verification

Run the focused patient API tests locally before merge. No schema change or migration is intended.
