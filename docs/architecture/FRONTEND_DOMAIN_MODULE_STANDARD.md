# Frontend domain module standard

- **Status:** Adopted incremental implementation standard
- **Scope:** `frontend/` only
- **Related architecture map:** `docs/architecture/FRONTEND_DEPENDENCY_MAP.md`
- **Rule:** This is a target convention for new and incrementally extracted domains; it does not claim that every existing feature already follows it.

## 1. Module layout

Use a domain folder when a feature has enough behavior to justify a boundary. Keep simple one-file features simple; do not create empty folders or wrappers solely to match a template.

```text
src/
  domains/
    patients/
      types.ts              # Frontend-facing domain types (reuse generated/shared types where available)
      api.ts                # Endpoint paths and payload/response mapping
      queries.ts            # Read hooks/state, only when shared by multiple views
      mutations.ts          # Write hooks/state, only when shared by multiple views
      components/           # Domain-specific reusable UI
      forms/                # Domain forms and field-level validation
      index.ts              # Deliberate public exports; optional
      *.test.ts(x)          # Pure, adapter, hook and component tests
```

A domain may initially remain in the existing `src/api/`, `src/pages/` and `src/components/` locations. Move files only when doing a bounded feature change; avoid a repository-wide move.

## 2. Dependency direction

```text
Page / route
  ├─ domain components and forms
  ├─ domain query/mutation state (when justified)
  └─ domain API adapter
       └─ shared API client
            └─ Django REST API

Domain types ──> no React, network, storage or page imports
Pure utilities ──> deterministic inputs/outputs; no React or network
Reusable UI ──> props and callbacks; no direct persistence or endpoint construction
```

Allowed dependencies:

- Pages may compose domain components, call domain adapters/hooks, and read the application authentication/permission boundary.
- Domain adapters may import the shared API client and domain/shared types. They must not import pages, React components or `ClinicContext`.
- Query/mutation hooks may depend on domain adapters and React. They must not duplicate transport, CSRF, or endpoint logic.
- Forms may depend on domain types and pure validation. Server validation remains authoritative.
- Shared components must not own domain-specific permissions, credentials, or persistence.
- `ClinicContext` remains a compatibility/application boundary during migration; new API-backed domain behavior must not be added to its legacy record collections.

## 3. API adapter contract

Each adapter operation must:

1. Use the centralized API client; never call `fetch` from a page or component.
2. Use endpoint paths and request/response fields verified against the current Backend `main` OpenAPI schema and serializer.
3. Export typed inputs and outputs; do not use `any` at the API boundary.
4. Preserve server pagination and explicit nullability.
5. Propagate normalized API errors. Do not silently substitute synthetic data after an API failure.
6. Avoid client-side authority for permission, financial totals, workflow status, or other server-owned decisions.

## 4. Request-state contract

List/detail and mutation workflows distinguish:

- `idle`: no request has been made.
- `loading`: request in progress; announce status accessibly.
- `success`: data or mutation is available.
- `empty`: successful collection response with no rows; never confuse with an error.
- `error`: unexpected network/server failure; offer retry only when retry is safe.
- `forbidden`: permission/authentication boundary rejected the request; do not offer a retry loop.
- `conflict`: server reports a state conflict (for example HTTP 409); preserve form input and explain resolution.
- `validation`: server rejected input (for example HTTP 400/422); preserve form input and associate errors with fields where possible.

Retry policy:

- GET/read operations may expose an explicit retry action.
- Mutations must not be retried automatically. A user retry is allowed only after explaining the result and checking whether the previous mutation may have committed; use idempotency keys when the Backend contract supports them.
- Stale or superseded requests must not overwrite newer state. Use cancellation or an active-request guard where applicable.

## 5. Permission and sensitive-data rules

- UI permissions are deny-by-default and improve usability only; Backend authorization is mandatory.
- A forbidden response must not be rendered as an empty collection.
- Do not persist patient, financial, session, token, or credential data in browser storage.
- Test fixtures and screenshots use synthetic data only. Logs and error messages must not expose sensitive payloads.

## 6. Required tests for a domain change

- Pure validation/mapping tests for normal, invalid, boundary and unknown enum cases.
- Adapter tests for URL, query parameters, payload shape, pagination and normalized errors.
- Component/page tests for loading, success, empty, error, forbidden, validation and conflict states relevant to that workflow.
- Permission-negative tests as well as allowed-role tests.
- A test that proves API failure does not fall back to mock/seed data.
- Typecheck, ESLint, full unit/component/page suite and production build.

## 7. Incremental adoption

1. Add characterization tests around the behavior being moved.
2. Extract one cohesive function or domain slice without changing its behavior.
3. Keep the old public import temporarily only if needed to avoid a broad migration; otherwise update call sites in the same commit.
4. Run the full frontend suite and inspect the diff for import cycles and scope creep.
5. Move the next slice only after the previous extraction is stable.

The first extraction under this standard is staff-record validation from `ClinicContext` into `src/utils/staffValidation.ts`. It is deliberately a pure utility extraction, not a rewrite of the 4,000-line context.
