# Frontend — DR Saadat

React + TypeScript client for the DR Saadat clinic system. The application is isolated under `frontend/`; it does not change Django configuration or backend dependencies. The repository's shared CI workflow contains a dedicated frontend job.

## Requirements

The supported and CI-pinned toolchain is:

- Node.js **22.23.5**
- npm **10.9.9**

Use these exact versions for reproducible local checks. The lockfile uses npm lockfile version 3.

## Local setup (PowerShell)

Run from the repository root:

```powershell
Set-Location .\frontend
Copy-Item .env.example .env
npm ci
npm run dev
```

Open the URL printed by Vite (default: http://127.0.0.1:5173).

Use `npm ci` for normal setup and clean installs; it installs exactly what `package-lock.json` describes and does not rewrite the lockfile. Use `npm install` only when intentionally changing dependencies, then review and commit the resulting lockfile together with `package.json`.

The default `VITE_DATA_MODE=mock` runs with clearly-labelled synthetic demonstration data. To use the Django API, set `VITE_DATA_MODE=api`. The API base remains same-origin: Vite proxies browser requests under `/api` to `http://127.0.0.1:8000`. The destination Backend intentionally does not enable CORS, so do not point the browser directly at port 8000 or add wildcard CORS headers.

For local HTTP development, run Django with `DJANGO_DEBUG=1` so its Secure cookies are not suppressed by an HTTP origin. This is strictly a local-development setting; production must use HTTPS and the secure cookie policy. The frontend sends the CSRF token returned by the API, uses HttpOnly session cookies, and never stores credentials or session identifiers in localStorage.

## Quality checks

Run from `frontend/`:

```powershell
node --version  # v22.23.5
npm --version   # 10.9.9
npm run typecheck
npm run lint
npm run test
npm run test:components
npm run test:pages
npm run test:coverage
npm run build
npm audit --audit-level=high
```

The CI dependency-audit policy blocks **high and critical** vulnerabilities across the dependency tree. Low and moderate findings remain visible in the audit output and must be reviewed during dependency updates; do not apply automatic force-fixes without reviewing compatibility and the lockfile diff. CI uses npm's cache keyed by `package-lock.json`, while `npm ci` remains the reproducible installation step.

`test:coverage` deliberately runs the same explicit test-file list as `test`, but reports only loaded production modules under `src/api/` and `src/utils/`; test files are excluded from the denominator. Do not replace it with unrestricted test discovery: platform-specific or host-application tests that are not part of the browser frontend suite must have their own supported runtime and fixtures. Coverage output is a measurement report; enforce a percentage threshold only after this source-only baseline has been measured and reviewed.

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

## Architecture

- [Current architecture map and trust boundaries](./docs/ARCHITECTURE.md)
- [Domain module conventions for new API-backed work](./docs/DOMAIN_MODULE_GUIDE.md)

New API reads should use the shared request lifecycle in `src/hooks/useApiRequest.ts`; manual retry is opt-in and limited to safe, idempotent reads.
