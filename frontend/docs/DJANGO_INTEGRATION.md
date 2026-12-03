# Django API integration

## Runtime modes

- `VITE_DATA_MODE=mock` is the current default. The copied reference UI continues to run with its existing local demo data.
- `VITE_DATA_MODE=api` is the target runtime for Django-backed screens. Do not enable it globally until the corresponding screen has been migrated away from the legacy ClinicContext storage operations.

The API client uses same-origin requests, HttpOnly Django session cookies, and the CSRF token returned by `GET /api/v1/auth/csrf/`. It does not store session identifiers or authorization claims in browser storage. In development, Vite proxies `/api` to `VITE_API_PROXY_TARGET` (default `http://127.0.0.1:8000`).

## Verified API adapters

The following paths and request/response fields were checked against the destination backend's URL configuration, views, and serializers on `main`:

| Adapter | Endpoints | Status |
|---|---|---|
| `auth.ts` | `/api/v1/auth/csrf/`, `login/`, `logout/`, `me/` | Client adapter exists; App/ClinicContext bootstrap still needs migration |
| `patients.ts` | `/api/v1/patients/`, `{uuid}/` | Typed list, detail, create and update adapter exists |
| `appointments.ts` | `/api/v1/appointments/`, `{uuid}/`, `{uuid}/cancel/` | Typed list, detail, create, update and cancel adapter exists |
| `doctors.ts` | `/api/v1/doctors/`, `{uuid}/` | Typed list, detail, create and update adapter exists |

## Important integration boundary

The source application's `ClinicContext` currently owns a large local data store and contains desktop-only auth/storage branches. The API adapters above are not yet wired into those screens. Keep the existing UI in mock mode until each domain is migrated end-to-end (loading, writes, loading/error states, and server permission failures). Never silently fall back from a failed API request to local mock data in API mode.

## Not yet represented by a backend contract

Inventory, reports aggregation, workday operations, and some desktop-only workflows do not have matching registered API endpoints in the audited backend. Those screens remain mock/demo-only until a real backend contract is implemented; do not invent URLs for them.
