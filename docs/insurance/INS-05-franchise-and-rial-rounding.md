# INS-05 — Contract franchise and Rial rounding

## Scope

This task adds the franchise percentage to a dated insurance contract and establishes one exact arithmetic policy for future insurance calculations.

- A contract stores `franchise_percent` as a decimal percentage from 0.00 through 100.00, inclusive.
- The percentage is configured while the contract is a draft. Activated contracts remain immutable; a changed policy requires a new contract/amendment record.
- A contract without an explicitly supplied franchise percentage defaults to 0.00%.
- All money values are Rial. No API, model, calculation, report, or UI layer may convert Rial to Toman or scale an entered amount.
- Percentage calculations use Python `Decimal`; binary floating-point inputs are rejected.
- Every non-negative fractional Rial result is rounded upward to the next whole Rial (`ROUND_CEILING`): 10.0 → 10, 10.1 → 11, 10.5 → 11, 10.9 → 11.
- The shared calculation primitive requires a whole-Rial base amount and a percentage in the inclusive 0–100 range, and returns a whole-Rial `Decimal`.

## API and integrity

- Contract create/read/update APIs expose `franchise_percent`.
- Only draft contracts may change the percentage, following the existing contract lifecycle.
- Serializer validation and a database CHECK constraint enforce the percentage range.
- Contract audit snapshots include the configured percentage.
- The rounding rule is a single application-wide policy, not a per-contract option. Historical treatment snapshots in later tasks must retain the effective percentage and calculation result.

## Explicit boundaries

This task does not yet calculate a complete treatment's patient/insurer shares or consume referral capacity.

- INS-06 owns annual/periodic limits and remaining capacity.
- INS-07 owns the referral entity, validity, and lifecycle.
- INS-08 owns capacity reservation, consumption, and release under transaction/locking.
- INS-09 through INS-12 own the treatment calculation modes, including actual/alternative service comparison and insurance-only registration.
- INS-13 and INS-14 own reception visibility and insurance-print/export filtering.
- INS-15 and INS-16 own the prohibition on insurance-only amounts affecting patient debt, revenue, commission, and ledger.

The business rules approved by the clinic owner are recorded in the project execution roadmap and must be implemented in their corresponding tasks; they are not silently pulled into INS-05.

## Verification

- Unit tests cover exact upward rounding, franchise calculations, zero/100% boundaries, fractional results, invalid percentages, invalid money inputs, and float rejection.
- API tests cover default percentage, create/update/read, validation range, audit snapshot, and immutability after activation.
