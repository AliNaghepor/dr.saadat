# INS-01 — Insurers and clinic contracts

## Scope

This bounded context owns the insurer directory and the clinic's dated agreements with insurers.

- Insurers have a normalized unique code, case-insensitive unique name, contact details, notes, and an active/inactive flag.
- Contracts belong to one insurer and have a unique contract number per insurer, a name, inclusive effective dates, notes, and a controlled lifecycle.
- New contracts start as drafts. Drafts may be edited. Activation is an explicit permission-protected command. Active contracts are immutable through the API; amendments require a new contract record.
- Contract validity on a date requires an active contract, an active insurer, and the date to fall within the inclusive effective range.
- Insurers and contracts are not hard-deleted. Actor and timestamp metadata are retained, and create/update/activation operations emit audit events.
- Creating a contract against an inactive or missing insurer is rejected.

## API

- `GET|POST /api/v1/insurance/insurers/`
- `GET|PATCH /api/v1/insurance/insurers/{insurer_id}/`
- `GET|POST /api/v1/insurance/contracts/`
- `GET|PATCH /api/v1/insurance/contracts/{contract_id}/`
- `POST /api/v1/insurance/contracts/{contract_id}/activate/`

Each operation requires its own `insurance.*` permission. There is no delete endpoint.

## Explicit non-goals

This task does not implement patient insurance policies, referrals, tariff versions, service mappings, coverage calculations, claims, receivables, or patient financial ledgers. Those are separate INS/FIN tasks and will consume this module through application contracts rather than cross-module ORM writes.

The A/B/C/D treatment reimbursement modes mentioned in the architecture boundary are not inferred or hard-coded here. Their exact financial semantics must come from an owner-approved policy specification before calculation or ledger posting is implemented.

## Integrity rules

- Contract end date cannot precede its start date.
- Contract number is unique within an insurer.
- Insurer code is normalized to uppercase before persistence.
- Contract number is normalized to uppercase before persistence.
- Contract status and effective dates are separate: an activated future-dated contract is not valid until its start date.
- All timestamps are timezone-aware; validity uses the clinic's configured local date.
