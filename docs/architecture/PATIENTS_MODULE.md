# Patients module

## Ownership and scope

The patients bounded context owns patient identity, clinic file numbers, demographic/contact data, patient-configurable option lists, OPG presence flag, allergies, medical conditions and current medications. It does not own doctors, appointments, treatments, insurance referrals, patient balances, payments or documents.

The installation model is one clinic per database. Patient records therefore belong to the installation's database boundary; the design does not add a speculative clinic/tenant foreign key.

## Identity rules

- Patient.id is an immutable UUID and is never exposed as the human file number.
- file_number is an eight-digit, server-generated sequence value.
- The sequence row is locked inside the patient-creation transaction. PostgreSQL uniqueness constraints remain the final guard against duplicate file numbers.
- Exactly one identity route is required: a valid ten-digit Iranian national ID or a unique alternate identifier.
- National ID validation includes the Iranian check digit; database partial unique constraints protect against concurrent duplicate creation.
- Contact numbers remain strings and preserve leading zeroes.

## Privacy and audit

Demographic access uses patients.read, patients.create and patients.update. Patient archiving/deactivation is not supported or exposed. Medical history and OPG presence are returned only by the separate medical endpoint, protected by patients.read and clinical.confidential.read; writes also require patients.update.

Medical-history updates deactivate prior rows and append replacements. Audit records store changed section names and active counts, not allergy, diagnosis or medication content.

## Search and pagination

Search stores a normalized server-side document. Query text maps Arabic/Persian yeh and kaf variants to Persian forms, normalizes Arabic/Persian digits to ASCII and performs token-wise matching across name, national ID, alternate ID, mobile and file number. The shared bounded paginator caps page size at 50.

## Deliberately deferred integrations

- Primary doctor relationship waits for the workforce/doctor bounded context.
- Organization autocomplete waits for a stable organization ownership decision.
- Last visit and account balance are query contracts from scheduling and finance, not copied columns in the patient module.
- Insurance-referral filtering and appointment/treatment/payment/document subresources are owned by insurance, scheduling, clinical, finance and documents.
- Option values are managed under settings.manage; a later settings UI can provide update/deactivation workflows.


Organization directory records are owned by the organizations module. Patients reference the current organization through organization_id; GET /api/v1/patients/{patient_id}/organization-history/ returns the effective-dated assignment history. Organization changes are audited without copying patient clinical data.
