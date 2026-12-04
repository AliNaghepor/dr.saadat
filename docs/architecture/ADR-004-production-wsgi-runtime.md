# ADR-004: Initial production WSGI runtime

- **Status:** Accepted
- **Date:** 2026-12-05
- **Related:** ADR-001, ADR-003, POSTGRESQL_CONNECTION_POOL.md

## Context

The backend is a synchronous Django REST Framework API. The primary development and target environment is Windows 11 x64, while CI currently validates on Linux. Django's `runserver` is a development server and is not suitable for production. The repository already exposes a WSGI application and has no current WebSocket or async request requirement.

## Decision

Use **Waitress 3.0.2** as the initial production WSGI server.

- Waitress is a pure-Python WSGI server supporting CPython on Windows and Unix.
- Use the existing `dr_saadat.config.wsgi:application` entry point through the repository's `dr_saadat.config.waitress` launcher.
- Initial baseline: one Waitress process with four request threads, bound to loopback by default.
- Keep the initial psycopg pool maximum at five connections per process. Process count, thread count, and pool size must be tuned together after representative load testing.
- Keep `runserver` strictly for local development and tests.
- Do not add a process supervisor or Windows service wrapper in this ADR; the installer/deployment phase must choose and test that integration.
- Waitress does not terminate TLS. LAN deployments must put it behind a trusted TLS reverse proxy and restrict direct access to the application listener. Never expose PostgreSQL to client machines.

## Startup and shutdown contract

1. Inject and validate all required environment configuration before process start.
2. Run `python manage.py check` as a deployment preflight. Apply reviewed migrations once through the release/maintenance process; never run migrations automatically in each web process.
3. Start Waitress with `python -m dr_saadat.config.waitress --listen=127.0.0.1:8000 --threads=4 dr_saadat.config.wsgi:application`. The launcher installs a Windows SIGBREAK handler that raises `KeyboardInterrupt`; Waitress catches it and closes its server and worker dispatcher. POSIX keeps the standard SIGINT behavior.
4. Liveness reports whether the HTTP process responds. Readiness separately verifies PostgreSQL and clinic provisioning; a process that is alive but not ready must not receive production traffic.
5. For a foreground stop, send Ctrl+Break on Windows or Ctrl+C on POSIX and wait for the process to exit. A future service wrapper must deliver an equivalent graceful control event and allow shutdown to complete; hard termination is not the normal stop path.
6. Do not start accepting production traffic until readiness succeeds after startup.

## Verification

- A subprocess smoke test starts the repository's actual Waitress launcher against the Django WSGI application, requests the liveness endpoint, and verifies that the process exits with code zero after the platform's graceful control signal.
- Existing health tests cover readiness when PostgreSQL or clinic provisioning is unavailable.
- The service-wrapper installation, TLS proxy configuration, Windows service recovery policy, and load-based capacity tuning remain release/deployment work and are not claimed complete here.

## Consequences

- One synchronous process is a conservative, easy-to-operate initial deployment shape on Windows.
- No ASGI/WebSocket capability is promised by this runtime.
- Capacity is bounded by the four request threads and process-local PostgreSQL pool; scaling must be deliberate and measured.
- Changing the server, adding async endpoints, or introducing multiple processes requires a compatibility and capacity review.
