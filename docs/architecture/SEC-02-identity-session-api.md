# Identity session API

The identity API uses Django server-side sessions. Passwords are verified by the configured Django authentication backend and are never returned by an endpoint.

## Endpoints

| Method | Path | Purpose | Access |
|---|---|---|---|
| GET | `/api/v1/auth/csrf/` | Issue the CSRF cookie and return a masked token | Public |
| POST | `/api/v1/auth/login/` | Authenticate username/password and establish a session | Public, CSRF required |
| POST | `/api/v1/auth/logout/` | Flush the current session | Authenticated, CSRF required |
| GET | `/api/v1/auth/me/` | Return the current user's safe identity, active roles and effective clinic permissions | Authenticated |
| GET | `/api/v1/auth/permissions/` | Return effective clinic permission codes | Authenticated |

## Browser/client flow

1. Request `GET /api/v1/auth/csrf/` and retain both the `csrftoken` cookie and the returned `csrf_token`.
2. Send `POST /api/v1/auth/login/` as JSON with `username` and `password`, the CSRF cookie, and `X-CSRFToken: <csrf_token>`.
3. Retain the HttpOnly `sessionid` cookie. The login operation rotates the session key and CSRF token; use the `csrf_token` returned by login for subsequent unsafe requests.
4. Use the session cookie for subsequent requests. Send the current token in `X-CSRFToken` for unsafe requests.
5. Call `GET /api/v1/auth/me/` to restore the current user's identity and permissions after application startup.
6. Send `POST /api/v1/auth/logout/` with CSRF protection to invalidate the server-side session.

The API does not expose session identifiers in JSON. It also does not expose password hashes, email addresses, staff flags, or internal profile identifiers through the current-user response.

## Access rules

- A regular account must be active, have an `IdentityProfile`, and not be locked.
- A Django superuser may authenticate without an `IdentityProfile`, as established by the identity foundation.
- The session authentication backend rechecks account access on every authenticated request. Locking or deactivating an account therefore blocks an already-issued session on its next request.
- Permission output contains only active clinic permission codes. Superusers receive the active permission catalog.
- Login failures use the same authentication error for an unknown username, incorrect password, inactive account, locked account, or regular account without a profile.
- Login rejects unknown JSON fields. Client-supplied role, permission, and account-state fields are never accepted.
- The login endpoint applies explicit CSRF protection even though it is public. Authenticated unsafe requests are protected by DRF session authentication.

This API intentionally does not implement account provisioning, password reset, temporary failed-login lockout, or user/role administration. Those workflows require separate audited application commands and policy decisions.
