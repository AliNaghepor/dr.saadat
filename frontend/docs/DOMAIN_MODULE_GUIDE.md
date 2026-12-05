# Frontend domain-module conventions

This guide defines the incremental pattern for new API-backed Frontend work. It does not require a big-bang move of existing pages or adapters.

## Recommended vertical slice

Keep transport adapters in the established `src/api/` boundary and group new domain UI/orchestration under `src/features/<domain>/`:

```text
src/
  api/
    <domain>.ts                 # API DTOs, query types and typed endpoint functions
  features/
    <domain>/
      hooks/                    # Domain-specific query/mutation orchestration
      components/               # Domain-only presentation components
      pages/                    # Domain screens (only when the route is ready)
      tests/                    # Domain hook/component tests and synthetic fixtures
  hooks/
    useApiRequest.ts            # Shared transport-agnostic request lifecycle
  components/                   # Truly cross-domain UI only
  utils/                        # Pure domain-independent helpers
```

For existing domains that already have `src/api/<domain>.ts` and `src/pages/Api*Page.tsx`, leave those paths in place until a separately reviewed migration. Do not duplicate an adapter just to match the proposed folder layout.

## Responsibilities

| Layer | Owns | Must not own |
|---|---|---|
| `src/api/client.ts` | fetch, same-origin cookies, CSRF, response parsing, `ApiError` | UI state, permissions, page behavior |
| `src/api/<domain>.ts` | Exact API DTOs, query/write types, endpoint paths and serialization | React hooks, JSX, local storage |
| `src/features/<domain>/hooks/` | Loading lifecycle, request orchestration, mapping DTOs to view models when needed | Raw fetch, invented API contracts, persistence of PHI |
| `src/features/<domain>/components/` | Accessible domain UI and local interaction | Transport/authentication implementation |
| `src/features/<domain>/pages/` | Screen composition, permission gates, query/form state | Duplicated global shell or API client |
| `src/utils/` | Pure reusable calculations, parsing and validation | React, network, browser storage |

## API and authorization rules

1. Read the actual Backend OpenAPI/serializer contract before defining a DTO or write payload. Keep API field names and nullability exact.
2. Use `apiRequest` only through a typed domain adapter. Do not call `fetch` from pages or components.
3. Treat server-issued `currentUser.apiPermissionCodes` as the authority for API-mode UI gates. Backend authorization remains mandatory.
4. Keep API DTOs distinct from legacy `src/types/index.ts` models unless a deliberate, tested mapper exists.
5. Never infer endpoints from the legacy Electron application. Do not display mock/demo records in API mode.
6. Never persist patient, clinical, financial or session data in browser storage. Do not log PHI or credentials.

## Request lifecycle and errors

- Use `useApiRequest` for asynchronous read requests that need shared idle/loading/success/empty/error/forbidden/conflict/validation states.
- Enable manual retry only for safe, idempotent reads. Do not retry POST/PATCH/DELETE mutations automatically or through a generic retry button.
- Preserve the API error classification: 403 → forbidden, 409 → conflict, 400/422 → validation; network/408/429/5xx may be manually retryable only when the caller opts in.
- A successful empty collection is an `empty` state, not an error.
- Keep form submission state separate from list/detail loading state. Mutation success should be reconciled with the relevant read/query, not assumed from a local optimistic update unless explicitly designed and tested.
- Render accessible feedback (`role="alert"` for errors, `role="status"` for progress) and retain a useful empty state.

## Testing conventions

- Unit-test pure mappers, validation and state classification with Node's test runner.
- Component/page tests use the shared jsdom setup and controlled module mocks; they must not require a live Backend or real patient data.
- Use synthetic identifiers and fixtures only. Cover permission-denied, loading, empty, successful, validation, forbidden/conflict and network/server failure paths as relevant.
- Test request counts and submitted payloads; do not merely assert that a component rendered.
- Keep each test command explicit. Do not replace the browser suite with unrestricted test discovery that pulls in Electron/host-only tests.

## Example: current patient directory

The current patient directory follows the same transport boundary:

```text
ApiPatientsPage
  ├─ reads currentUser.apiPermissionCodes
  ├─ calls patientsApi.list(...)
  └─ patientsApi (src/api/patients.ts)
       └─ apiRequest (src/api/client.ts)
            └─ same-origin Django session API
```

The patient directory is the first consumer of the shared request lifecycle. New domains should follow this shape, then add domain-specific hooks/components as their workflows become substantial.

## Migration policy

- Introduce the convention for new work first; do not mass-move stable pages or adapters.
- Extract shared behavior only after a focused consumer and tests demonstrate the contract.
- Keep legacy/mock and API modes explicit and isolated.
- Each domain migration must preserve permission behavior, serializer contracts, loading/empty/error states and existing user-visible behavior.
- Keep Frontend changes within `frontend/`; changes to shared permission registries or Backend contracts require their own scope review.
