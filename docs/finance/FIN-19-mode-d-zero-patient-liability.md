# FIN-19 — Mode D must not create patient liability

Mode D (insurance-only) treatment has a zero patient share. The calculated patient portion is represented as a separate insurance-only waiver and must never be posted as patient debt.

The regression creates a patient with a pre-existing debt, records a Mode D treatment through the public treatment API, and verifies:

- The API response has patient_share = 0.00.
- The insurance-only waiver remains separately represented.
- The pre-existing patient balance is unchanged.
- No new patient-ledger entry is created by the Mode D treatment.

All test data is synthetic and uses pytest's isolated PostgreSQL database.
