# Windows desktop shell

This Electron shell is an API-only client. It does not contain a local database, clinic storage IPC, local authentication implementation, or mock-data fallback.

## Runtime contract

- The renderer is served from a loopback-only HTTP server created by the Electron main process.
- The same server proxies only `/api/*` requests to the configured Django API. Unsafe API methods are accepted only when the renderer's `Origin` (or fallback `Referer`) matches the exact loopback renderer origin; only then is the upstream Origin set for Django's CSRF validation.
- Host mode accepts only `http://127.0.0.1` or `http://localhost` API origins.
- Client mode requires HTTPS. Normal TLS certificate validation remains enabled.
- Runtime configuration is read from `%ProgramData%\SaadatClinic\config\client.json`.
- Missing configuration or an unreachable API returns an explicit 503 error. The application must not switch to mock mode.

Example Host configuration:

```json
{
  "mode": "host",
  "apiBaseUrl": "http://127.0.0.1:8000"
}
```

Example Client configuration:

```json
{
  "mode": "client",
  "apiBaseUrl": "https://clinic-host.example.invalid"
}
```

The installer must create this file with restrictive ACLs. Client API addresses must be HTTPS; do not disable certificate validation to work around an invalid certificate.

## Build prerequisites

The Windows packaging build requires:

- Node.js 22.23.5 x64 and npm 10.9.9 for the frontend build
- A generated `frontend/dist` built with `VITE_DATA_MODE=api`
- The verified `artifacts/offline` prerequisite bundle
- The Windows service installer scripts under `scripts/installer`

The desktop dependency lockfile must be generated and committed before a reproducible `npm ci` build is enabled. No installer is claimed complete by the shell alone.
