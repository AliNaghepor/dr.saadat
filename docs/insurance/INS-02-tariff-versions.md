# INS-02 — Tariff catalog and effective-dated price versions

## Scope

This task adds the clinic's manageable tariff catalog to the insurance bounded context:

- `TariffCategory`: coded, ordered, activatable categories.
- `Tariff`: stable service identity with a unique normalized code, name, category, description, and active state.
- `TariffVersion`: immutable Rial price with a sequential version number and an inclusive effective-date interval.

## Integrity rules

- All prices are integer Rial amounts; zero is allowed for genuinely free services.
- `valid_from` and `valid_to` use Gregorian ISO dates in the API and are inclusive.
- `valid_to` cannot precede `valid_from`.
- Effective-date intervals for the same tariff cannot overlap. Version creation locks the tariff row before checking overlap and assigning the next version number, serializing concurrent writers.
- Gaps between versions are allowed; resolving a date in a gap returns not found rather than silently reusing an old price.
- A tariff code is stable. A tariff's category cannot change after price versions exist.
- Price versions have no update or delete API. A correction is a new version with a new effective period; historical versions remain available.
- Deactivation preserves catalog and version history and prevents new versions/resolution for that tariff.

## API

- `GET|POST /api/v1/insurance/tariff-categories/`
- `GET|PATCH /api/v1/insurance/tariff-categories/{category_id}/`
- `GET|POST /api/v1/insurance/tariffs/`
- `GET|PATCH /api/v1/insurance/tariffs/{tariff_id}/`
- `GET|POST /api/v1/insurance/tariffs/{tariff_id}/versions/`
- `GET /api/v1/insurance/tariffs/{tariff_id}/version/?on=YYYY-MM-DD`

Each endpoint has an independent `insurance.tariff_*` permission. There are no hard-delete endpoints and no mutation endpoint for a price version.

## Boundary

This task does not calculate insurance coverage, patient shares, insurer claims, or patient ledger postings. It also does not yet replace the client-provided price snapshots in treatment creation; that cross-module integration must use the tariff-version resolver and will be completed with the treatment/insurance policy workflow. A/B/C/D reimbursement rules remain unimplemented until their semantics are approved.
