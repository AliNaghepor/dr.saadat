# SEC-15–SEC-17 HTTP, logging, and API security controls

## HTTP and browser security (SEC-15)

- Authentication is session-cookie based; login and state-changing authenticated requests are CSRF protected.
- CSRF token bootstrap returns a masked token in the response body and sets an HttpOnly cookie. Browser clients send the returned token in the CSRF request header.
- Session and CSRF cookies are Secure outside DEBUG, HttpOnly, and SameSite=Lax.
- Production defaults to HTTPS redirect and one-year HSTS. HSTS subdomain coverage and preload are opt-in and disabled by default.
- Additional CSRF trusted origins must be explicitly configured with `DJANGO_CSRF_TRUSTED_ORIGINS` as comma-separated plain origins; production requires HTTPS and HTTP is accepted only with DEBUG enabled. Paths, credentials, query strings, fragments, invalid ports, and empty entries are rejected.
- CORS is intentionally not enabled. The API is same-origin by default; do not add wildcard origins or credentialed cross-origin access without a separately reviewed client-origin policy.
- The application does not trust forwarded-protocol headers by default. A future reverse-proxy deployment must document and constrain the trusted proxy boundary before enabling proxy SSL headers.

## Logging and error privacy (SEC-16)

- JSON logs use a fixed field allowlist and do not serialize exception tracebacks or arbitrary LogRecord attributes.
- Credential and patient/clinical key-value fields are redacted before output.
- API 500 responses remain generic and exception details are not returned to clients.
- Application code must not log request bodies, serializer payloads, database URLs, environment dictionaries, secrets, access tokens, patient identifiers, or clinical content. Redaction is a defense-in-depth control, not permission to log sensitive data.

## Direct API authorization (SEC-17)

- UI visibility is not an authorization boundary. Protected API views enforce authentication and permission checks on the server for every request.
- Regression tests call management and audit endpoints directly, verifying anonymous requests receive 401 and authenticated accounts without the required permission receive 403.
- Each new endpoint must declare explicit authentication/permission behavior and include direct API positive and negative tests.

## Verification

The automated suite covers CSRF bootstrap and enforcement, cookie flags, HTTP-to-HTTPS redirect, HSTS, absence of implicit CORS headers, CSRF origin parsing, sensitive-value log redaction, sanitized error responses, and direct API authorization.

The Django test settings disable HTTPS redirects and HSTS only for the in-process HTTP test server. Production defaults remain enabled when DEBUG is false. No database migration is introduced by this package.
