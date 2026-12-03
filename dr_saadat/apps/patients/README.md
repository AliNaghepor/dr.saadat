# Patients module

Owns patient identity, clinic file numbers, demographics, patient options and structured medical history.

- Patient UUID is the immutable internal identifier; file number is a separate, server-generated display identifier.
- File numbers are allocated under a PostgreSQL row lock and protected by a unique constraint.
- National IDs are checksum-validated and unique; patients without one must have a unique alternate identifier.
- Search normalizes Persian/Arabic letter variants and Persian/Arabic digits.
- Medical history is a separately permission-gated API resource; replaced rows are deactivated rather than deleted.
- Patient archiving/deactivation is not a product capability; every patient remains available through the normal permission-checked APIs.
- Audit events contain resource IDs, file numbers and changed section names, never medical values.
- Workforce doctor links, insurer referrals, financial balances and appointment/treatment subresources are owned by their future modules and are intentionally not duplicated here.

## API

- GET/POST /api/v1/patients/
- GET/PATCH /api/v1/patients/{patient_id}/
- GET/PUT /api/v1/patients/{patient_id}/medical/
- GET/POST /api/v1/patients/options/

Patient list pagination uses the shared 50-item maximum. Medical history requires patients.read and clinical.confidential.read; updates additionally require patients.update.
