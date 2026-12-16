# Frontend dependency and module map

- **Status:** Static architecture baseline
- **Reviewed revision:** `d4a88166c4dd1d7f5c437f33589c93d5e1b06b02`
- **Scope:** `frontend/` only
- **Method:** Static review of the entry point, application shell, context, API adapters, pages, shared permission data, types and utility modules. This is a source-level map, not a generated runtime dependency graph.

## 1. Runtime entry and composition

```text
index.html
  └─ src/main.tsx
       ├─ src/index.css
       ├─ Vazirmatn font
       └─ src/App.tsx
            ├─ ClinicProvider / useClinic
            │    ├─ API authentication adapter (API mode)
            │    ├─ legacy clinic state and persistence (mock/desktop mode)
            │    ├─ shared permission registry and policy
            │    ├─ initial synthetic data
            │    └─ domain utility functions
            ├─ layout: WindowFrame, Header, Sidebar, BottomBar
            ├─ authentication/setup screens
            ├─ WorkDayModal
            └─ lazy-loaded pages
```

The application is a single React SPA. `main.tsx` mounts `App`; `App` owns the top-level provider and chooses the screen based on authentication, data mode, permission and active module. Page-level code is lazy-loaded from `App.tsx`.

## 2. Current layers and ownership

| Layer | Current location | Responsibility | Dependency rule |
|---|---|---|---|
| Entry/composition | `src/main.tsx`, `src/App.tsx` | Bootstrap, app shell, auth gates, module routing | May compose all lower layers; domain rules should not accumulate here |
| Shared application state | `src/context/ClinicContext.tsx` | User/session projection, active module/patient, legacy clinic records, persistence and many domain commands | Current central coupling point; new API domains should not add more unrelated state here |
| API transport | `src/api/client.ts`, `config.ts` | Same-origin fetch, credentials, CSRF, error normalization and data mode | API adapters depend on transport; UI must not implement fetch/CSRF itself |
| API adapters | `src/api/*.ts` | Typed endpoint operations for auth, patients, appointments, doctors, staff, treatments, finance and insurance | Depend on API transport and shared types; must not depend on React pages or ClinicContext |
| Pages | `src/pages/*.tsx` | Screen composition, user interaction, request state and permission gates | May depend on adapters, context and reusable components; must not bypass adapters |
| Components | `src/components/**` | Reusable visual and interaction elements | Prefer props/callbacks; avoid direct domain persistence |
| Domain types | `src/types/index.ts` | Shared frontend-facing domain and UI types | Leaf dependency; avoid importing UI or API implementation |
| Pure utilities | `src/utils/*.ts` | Validation, authorization projection, date/money calculations, formatting and deterministic rules | Prefer deterministic functions with focused tests; no direct UI or network dependencies |
| Shared policy data | `shared/permission-registry.json`, `shared/permission-policy.json` | Permission vocabulary and role restrictions | Consumed by authorization/context code; changes require policy review |
| Synthetic seed data | `src/data/initialData.ts`, `iran-1405-v1-tariffs.ts` | Mock/demo mode only | Must never become a silent fallback in API mode |

## 3. API dependency flow

```text
Page / feature component
        │
        ▼
Domain API adapter (patients, appointments, finance, ...)
        │
        ▼
Shared API client
  ├─ same-origin base URL
  ├─ credentials: include
  ├─ CSRF token lifecycle
  └─ normalized API errors
        │
        ▼
Django REST API
```

The API client owns HTTP mechanics. Adapters own endpoint paths and request/response types. Pages own presentation state and translate API outcomes into loading, empty, error, forbidden and success states. The server remains authoritative for authentication and authorization.

## 4. Important current coupling and gaps

1. **ClinicContext is oversized.** It imports the shared permission registry/policy, initial data, API authentication and a broad set of patient, appointment, treatment, finance, insurance, workforce, inventory, backup and authorization utilities. Its interface also exposes many domain collections and commands. This makes unrelated feature changes converge on one module and increases regression risk.
2. **API and legacy page routing are not uniformly connected.** The current `App.tsx` routes `patients` to `ApiPatientsPage` in API mode, but routes `appointments` to `AppointmentsPage` in both modes. `ApiAppointmentsPage` and the appointments adapter exist, but the API page is not selected by this route in the reviewed revision. Do not treat the existence of an adapter/page as proof of an operational end-to-end workflow.
3. **Several API adapters are ahead of UI integration.** Adapter presence is not a completion signal. Each domain needs an explicit route, permission gate, request-state behavior, and tests before being called operational.
4. **Legacy state remains broad.** The context still initializes many legacy collections and exposes legacy commands. API mode has guards against persisting clinic records to local storage, but future refactors must preserve that boundary.
5. **Permission policy is duplicated across layers by design, but must remain consistent.** The context maps server grants to module entry; API pages separately inspect raw permission codes for individual operations. Backend authorization is still mandatory.
6. **Test coverage is uneven.** Unit tests cover several pure utilities; component and page integration coverage is still narrow. Browser/E2E coverage is not present in this revision.

## 5. Rules for future module boundaries

- A feature page calls its domain adapter; it does not construct endpoint URLs or call `fetch` directly.
- An adapter depends on the shared API client and domain types only. It must not import React, page components or ClinicContext.
- Reusable components receive data and callbacks through props. They do not own API credentials, session state or persistence.
- Pure utilities remain deterministic and independent of browser storage, network and React.
- Permission checks are deny-by-default in the UI and are repeated authoritatively by the Backend.
- API mode must fail visibly on API errors; it must never fall back silently to `initialData` or mock records.
- Sensitive patient, financial and session data must not be persisted in browser storage or written to test artifacts/logs.
- Split ClinicContext incrementally only after characterization tests cover the behavior being moved. Do not combine a structural refactor with domain behavior changes.

## 6. Recommended incremental target

```text
App shell
  ├─ Auth/session boundary
  ├─ Navigation + permission boundary
  └─ Domain route
       ├─ Page
       ├─ Feature components
       ├─ Domain hooks/state (when justified)
       ├─ Domain API adapter
       ├─ Domain types
       └─ Domain tests
Shared foundations: API client, error contract, permission vocabulary, date/money primitives
```

This is a target boundary, not a claim that the current code already has this structure. The next safe architecture task is to add characterization tests and extract one bounded domain at a time; a wholesale ClinicContext rewrite is explicitly out of scope.

## 7. First bounded extraction and shared request-state foundation

The first incremental extraction moves `normalizeAndValidateStaffRecord` from `ClinicContext.tsx` to the pure utility `src/utils/staffValidation.ts`. Characterization tests cover supported roles, normalization, invalid values, duplicate national IDs, compensation rules and doctor commission settings. The context continues to expose the same operation through its existing call sites; this is not a context rewrite.

A shared request-state contract now lives in `src/api/requestState.ts`, with its accessible renderer in `src/components/common/ApiRequestState.tsx`. The contract distinguishes idle, loading, success, empty, unexpected error, forbidden, conflict and validation outcomes. The patients and appointments API pages use the shared renderer for collection loading, empty, forbidden and read-error states, plus patient/appointment mutation validation and conflict outcomes. This is an initial adoption slice; other API pages still need gradual migration.

## 8. Navigation state extraction (DR-04-01)

The active module selection is now owned by `src/context/ClinicNavigationContext.tsx`, a UI/navigation boundary with no dependency on ClinicContext or domain modules. The root composition mounts `ClinicNavigationProvider` outside `ClinicProvider`; the latter consumes the navigation hook and continues to expose `activeModule` and `setActiveModule` through the existing ClinicContext contract as a transitional compatibility projection.

`App.tsx`, `layout/Sidebar.tsx` and `layout/Header.tsx` now read navigation state directly from `useClinicNavigation`. Existing feature consumers can continue using `useClinic` while they are migrated incrementally. This extraction changes ownership of the UI state only: it does not change module identifiers, permission policy, authentication/session behavior, domain records, API calls or persistence.

A focused component test verifies the default dashboard selection and a transition to the patients module. ClinicContext remains a compatibility/application boundary; this slice does not claim that the broader context has been decomposed.


## 9. Patient selection domain hook (DR-04-01)

Active-patient selection and its patient-scoped installment projection are now owned by `src/context/useClinicPatientSelection.ts`. The hook receives current authorization/data visibility, the current patient collection, state setters, and explicit storage access callbacks. It does not import ClinicContext, API adapters, or UI components.

The compatibility context still exposes `setActivePatient`, but delegates selection behavior to the hook. This keeps the existing consumer contract while moving patient-selection policy, stale asynchronous response protection, and restricted installment cleanup into a bounded domain hook. Desktop IPC is supplied as injected callbacks rather than accessed by the hook directly.

Focused component tests cover active-patient membership, denial before clinic data is exposed, denial without patient-record permissions, referral selection reset, and restricted installment selection cleanup. This is another incremental extraction; ClinicContext still owns the underlying record collections and broader domain commands.
