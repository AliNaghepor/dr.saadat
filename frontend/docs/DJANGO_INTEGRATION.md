# Django API integration

## Runtime modes

- `VITE_DATA_MODE=mock` is the current default. The copied reference UI continues to run with its existing local demo data.
- `VITE_DATA_MODE=api` selects the Django-backed runtime. The session bootstrap and login/logout flow are now connected; domain screens must still be migrated individually before this mode is suitable for daily clinic work.

The API client uses same-origin requests, HttpOnly Django session cookies, and the CSRF token returned by `GET /api/v1/auth/csrf/`. It does not store session identifiers or authorization claims in browser storage. In development, Vite proxies `/api` to `VITE_API_PROXY_TARGET` (default `http://127.0.0.1:8000`).

## Verified API adapters

The following paths and request/response fields were checked against the destination backend's URL configuration, views, and serializers on `main`:

| Adapter | Endpoints | Status |
|---|---|---|
| `auth.ts` | `/api/v1/auth/csrf/`, `login/`, `logout/`, `me/` | Connected to App/ClinicContext; HttpOnly session cookie + in-memory CSRF token |
| `patients.ts` | `/api/v1/patients/`, `{uuid}/` | Typed list, detail, create and update adapter exists |
| `appointments.ts` | `/api/v1/appointments/`, `{uuid}/`, `{uuid}/cancel/` | Typed list, detail, create, update and cancel adapter exists |
| `doctors.ts` | `/api/v1/doctors/`, `{uuid}/` | Typed list, detail, create and update adapter exists |

## Authentication and authorization bridge

- API-mode session bootstrap checks `/api/v1/auth/me/`; login obtains CSRF first and posts credentials; logout invalidates the server session.
- API mode bypasses the legacy browser/Electron clinic-data storage helpers. It does not read or write clinic records through `localStorage`.
- Django roles `manager` and `software_support` are deliberately represented by a neutral frontend role so legacy role shortcuts cannot grant broad client access.
- Only `patients.read` currently maps to patient-directory navigation, list, and search presentation. It does not grant the frontend's `open_patient_record` capability: the current patient read serializer exposes demographics only, not the full clinical, financial, and insurance record required by the legacy patient detail screen. Unknown backend permissions are ignored. Patient create/update and all other permission bridges remain disabled until their UI actions use the matching API endpoints.
- The backend remains the authorization authority. The frontend permission bridge controls presentation only and does not replace Django permission checks.

## Important integration boundary

The source application's `ClinicContext` still owns the legacy domain model. Patient API adapters exist but are not yet wired into the patient list and mutations. Keep API mode limited to integration testing until each domain is migrated end-to-end (loading, writes, loading/error states, and server permission failures). Never silently fall back from a failed API request to local mock data in API mode.

## Not yet represented by a backend contract

Inventory, reports aggregation, workday operations, and some desktop-only workflows do not have matching registered API endpoints in the audited backend. Those screens remain mock/demo-only until a real backend contract is implemented; do not invent URLs for them.
