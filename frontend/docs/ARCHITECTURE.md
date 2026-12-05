# Frontend architecture map

**Repository:** `AliNaghepor/dr.saadat`  
**Reviewed revision:** `d4a88166c4dd1d7f5c437f33589c93d5e1b06b02`  
**Reference repository:** `DarkNightmare325/dr` — the source UI is an Electron/local-storage application; its storage and IPC implementation is not a browser API architecture.

## Runtime composition

```mermaid
flowchart TD
  Entry["src/main.tsx"] --> App["src/App.tsx"]
  App --> License["LicenseActivation boundary"]
  License --> Provider["ClinicProvider"]
  Provider --> Context["ClinicContext"]
  Provider --> Content["AppContent"]
  Content --> Shell["WindowFrame / Header / Sidebar / BottomBar"]
  Content --> Router["activeModule switch + lazy pages"]
  Router --> Mock["Legacy/mock pages"]
  Router --> Api["API-backed pages"]
  Mock --> Context
  Context --> Local["localStorage / desktop storage bridge"]
  Api --> Adapters["src/api/*"]
  Adapters --> Client["src/api/client.ts"]
  Client --> Server["Django REST API"]
  Api --> Authz["currentUser.apiPermissionCodes"]
  Authz --> Context
```

- `main.tsx` mounts `App` and global styles/fonts.
- `App.tsx` owns the application shell, theme initialization, authentication/bootstrap gates, module selection, lazy page loading and the API/mock page split.
- `ClinicProvider` wraps the application. `ClinicContext` currently serves both legacy local-first domain state and the session/user facade needed by API mode.
- In API mode, `ClinicContext` deliberately avoids legacy browser/desktop record persistence. API-backed pages call typed adapters under `src/api/`; the centralized client owns fetch, cookie credentials, CSRF and API error parsing.
- Permission checks for API pages use server-issued `apiPermissionCodes`. Legacy UI permission helpers are not a substitute for server authorization.

## Module inventory and responsibilities

| Area | Current location | Responsibility / boundary |
|---|---|---|
| Entry and shell | `src/main.tsx`, `src/App.tsx`, `src/components/layout/` | Mount, shell, navigation, mode-aware page selection |
| Authentication/session facade | `src/context/ClinicContext.tsx`, `src/api/auth.ts` | Bootstrap/login/logout and current user; context still contains legacy domain state |
| HTTP transport | `src/api/client.ts` | Only shared fetch boundary; credentials, CSRF, response parsing and `ApiError` |
| API adapters and DTOs | `src/api/{patients,appointments,doctors,finance,insurance,staff}.ts` | Typed endpoint paths, request/response shapes and query serialization |
| API pages | `src/pages/Api*Page.tsx` and related panels | API-mode screens, permissions, view state and user interaction |
| Legacy/demo pages | `src/pages/*Page.tsx` | Local-first/demo workflows; must not be presented as persisted API functionality |
| Shared UI | `src/components/` | Reusable layout, auth, dental, treatment, workday and print components |
| Domain types | `src/types/index.ts` | Legacy UI/domain model types; API DTOs currently live with their adapters |
| Pure domain utilities | `src/utils/` | Validation, authorization, Jalali dates, financial calculations and domain rules |
| Tests | `src/**/*.test.*`, `src/test/` | Node unit tests and isolated jsdom component/page tests |
| Cross-cutting policy | `shared/permission-registry.json`, `shared/permission-policy.json` | Shared permission identifiers and role policy |

## Data and trust boundaries

### API mode

1. The session bootstrap resolves the current user and server grants.
2. A page checks the exact server permission code before rendering protected data or enabling an action.
3. The page calls a typed adapter in `src/api/<domain>.ts`.
4. The adapter calls `apiRequest`; components do not call `fetch` directly.
5. The client sends same-origin session cookies and CSRF on unsafe methods and converts API error envelopes to `ApiError`.
6. The page maps the API DTO to presentation state. DTO field names and accepted write fields must follow the actual Backend serializer/schema.

### Mock / legacy mode

Legacy pages use the existing `ClinicContext` domain state and legacy persistence. API mode has explicit guards against reading or writing those clinic records through browser storage or desktop IPC. Never use mock data to fill gaps in API mode or imply that an unconnected workflow is persisted.

## Dependency rules

- UI pages/components may depend on domain hooks and typed API adapters; they must not implement their own transport, CSRF or cookie handling.
- API adapters may depend on `apiRequest` and API DTO types. They must not import React or page/component code.
- Shared pure utilities must not depend on React, browser storage or API page modules.
- API-mode authorization comes from Backend-issued grants. Hiding a button is UX, not a replacement for Backend authorization.
- Do not persist patient, clinical, financial or session data in `localStorage`, `sessionStorage` or IndexedDB.
- Do not add, infer or rename Backend endpoints/fields. Verify the live OpenAPI/serializer contract first.
- Keep changes inside `frontend/` for Frontend work; do not modify Backend, migrations or Backend CI.

## Known architectural debt and planned boundaries

- `src/context/ClinicContext.tsx` is approximately 4,169 lines at the reviewed revision. It combines authentication facade, navigation, legacy domain state, validation and persistence orchestration. It is a migration boundary, not a pattern to copy into new API features.
- API adapters are already separated by domain, but API page state is still largely implemented with page-local `useState` and repeated loading/error handling.
- The legacy reference repository couples React state to Electron IPC and local persistence. Its visual behavior and domain rules are useful references; its storage/runtime coupling is not.
- Refactor of `ClinicContext` is intentionally separate (FE-ARC-02): first add characterization tests and map state ownership, then extract one domain at a time without behavior changes.
- New API feature work should follow the domain-module conventions in [DOMAIN_MODULE_GUIDE.md](./DOMAIN_MODULE_GUIDE.md). The shared request-state primitive is introduced under `src/hooks/useApiRequest.ts`.

## Verified implementation examples

- Patient API flow: `src/pages/ApiPatientsPage.tsx` → `src/api/patients.ts` → `src/api/client.ts`.
- Appointment API flow: `src/pages/ApiAppointmentsPage.tsx` → `src/api/appointments.ts` → `src/api/client.ts`.
- Permission source: `ClinicContext` session bootstrap → `currentUser.apiPermissionCodes` → page-level grant checks.
- Component test setup: `src/test/setupDom.ts`; page integration tests use controlled module mocks and synthetic fixtures.
