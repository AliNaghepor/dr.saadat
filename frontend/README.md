# Frontend — DR Saadat

React + TypeScript client for the DR Saadat clinic system. The application is isolated under `frontend/`; it does not change Django configuration, backend dependencies, or shared CI workflows.

## Requirements

- Node.js 20.19+ or 22.12+
- npm 10+

## Local setup (PowerShell)

```powershell
Set-Location .\frontend
Copy-Item .env.example .env
npm install
npm run dev
```

Open the URL printed by Vite (default: http://127.0.0.1:5173).

The default `VITE_DATA_MODE=mock` runs with clearly-labelled synthetic demonstration data. To use the Django API, set `VITE_DATA_MODE=api`. The API base remains same-origin: Vite proxies browser requests under `/api` to `http://127.0.0.1:8000`. The destination Backend intentionally does not enable CORS, so do not point the browser directly at port 8000 or add wildcard CORS headers.

For local HTTP development, run Django with `DJANGO_DEBUG=1` so its Secure cookies are not suppressed by an HTTP origin. This is strictly a local-development setting; production must use HTTPS and the secure cookie policy. The frontend sends the CSRF token returned by the API, uses HttpOnly session cookies, and never stores credentials or session identifiers in localStorage.

## Quality checks

```powershell
npm run typecheck
npm run lint
npm run test
npm run build
```

## Current scope

- Responsive application shell, RTL navigation, Persian typography and the reference product's royal-navy/gold design language.
- Session-based login adapter and centralized CSRF-aware API client.
- Patient list/search/create flow against the current DRF contract.
- Appointment list/create flow against the current DRF contract.
- Dashboard uses synthetic data only in mock mode; API mode does not display fake aggregates.
- Remaining clinical, finance, insurance, workforce, inventory, reporting, document and settings workflows are mapped in `docs/REFERENCE_AUDIT.md`. They are not represented as operational until their UI and API integration are implemented.

## API contract references

- `/api/v1/auth/csrf/`, `login/`, `logout/`, `me/`, `permissions/`
- `GET/POST /api/v1/patients/`, `GET/PATCH /api/v1/patients/{uuid}/`
- `GET/POST /api/v1/appointments/`
- `GET /api/v1/doctors/`

Backend errors are expected as `{ error: { code, message, details } }`. Collection endpoints use page-number pagination with `count`, `next`, `previous`, and `results`. Strict serializers reject unknown/read-only fields; send only fields verified in the request serializer.

## Product deployment boundary

This increment is a browser-based frontend foundation, not a finished desktop installer or offline-sync implementation. The eventual desktop host, encrypted local data lifecycle, backup/restore, multi-device synchronization, and Android client need a separately reviewed deployment architecture. No sensitive patient data is cached in browser localStorage.
