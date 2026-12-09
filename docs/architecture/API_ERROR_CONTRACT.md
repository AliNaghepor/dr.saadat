# API error response contract

- **Status:** Accepted baseline for CORE-07
- **Scope:** HTTP API errors returned by Django REST Framework
- **Compatibility:** Error codes and response fields are stable API contract; changing or removing one requires a versioned compatibility decision.

## Response envelope

Every handled API error uses the same JSON envelope. The HTTP status line remains authoritative for transport semantics; the status is not duplicated in the body.

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Request validation failed.",
    "details": [
      {
        "field": "phone_number",
        "code": "invalid",
        "message": "Enter a valid phone number."
      }
    ]
  }
}
```

Rules:

- `error.code` is a stable uppercase identifier. Clients must branch on this value, not on localized or human-readable message text.
- `error.message` is a safe, generic summary suitable for display or translation by clients.
- `error.details` is always an array. It is populated for validation errors and empty for other error classes.
- Validation detail fields use dotted paths for nested objects and bracketed indexes for list items. A non-field error uses `field: null`.
- Validation detail `code` is the stable validator code supplied by Django REST Framework where available. Shared strict serializers use `unknown` for undeclared or read-only input fields; invalid query and pagination parameters use field-level validation details.
- Custom validators must not echo raw submitted values in error messages; messages must describe the violated rule without repeating patient identifiers, credentials, or other sensitive input.
- Error responses must not contain tracebacks, SQL, database URLs, credentials, signing keys, filesystem paths, internal exception messages, or patient data not required to explain a field validation failure.
- The HTTP response status is authoritative. Do not infer success/failure from the body message.
- Every HTTP response carries an `X-Request-ID` header. Error responses document this header; `429` responses also document the optional `Retry-After` header. The identifier is also available in request context and is included in unexpected-exception logs; see [REQUEST_ID.md](REQUEST_ID.md). It does not change the error envelope.

## Standard error registry

| HTTP | Error code | Meaning |
|---:|---|---|
| 400 | `VALIDATION_ERROR` | Input failed serializer or application validation |
| 400 | `REQUEST_PARSE_ERROR` | Request body is malformed or cannot be parsed |
| 400 | `REQUEST_ERROR` | Other malformed or invalid request |
| 401 | `AUTHENTICATION_REQUIRED` | Authentication credentials are missing |
| 401 | `AUTHENTICATION_FAILED` | Supplied authentication credentials are invalid |
| 403 | `PERMISSION_DENIED` | The authenticated actor is not allowed to perform the action |
| 404 | `RESOURCE_NOT_FOUND` | The requested resource or route does not exist |
| 405 | `METHOD_NOT_ALLOWED` | HTTP method is not supported by the route |
| 406 | `NOT_ACCEPTABLE` | Requested response representation is not supported |
| 409 | `CONFLICT` | Command conflicts with current resource state or a uniqueness/concurrency rule |
| 415 | `UNSUPPORTED_MEDIA_TYPE` | Request content type is unsupported |
| 429 | `RATE_LIMITED` | Request was throttled |
| 500 | `INTERNAL_ERROR` | Unexpected server-side failure; response is sanitized |
| 503 | `SERVICE_UNAVAILABLE` | Service or required dependency is temporarily unavailable |

## Implementation and ownership

- The transport-level exception handler lives in `dr_saadat.apps.core.api.exceptions`.
- Domain/application code must not depend on DRF or HTTP status codes. API adapters translate application/domain outcomes into transport exceptions.
- `Conflict` and `ServiceUnavailable` are transport exceptions for API adapters; do not raise them from domain entities or policies.
- Known DRF and Django validation exceptions are translated to the registry above. Unexpected exceptions return a generic `500 INTERNAL_ERROR` envelope and their original message is not returned to the client; the exception class and request ID are logged. CORE-09 will make request context available to structured log records.
- Health/readiness failures use the same error envelope when the endpoint returns a failure status.
- Successful response shapes are not changed by this task.

## Verification

Automated tests cover validation flattening, known HTTP/DRF exception mapping, sanitized unexpected failures, and readiness failure responses. New API endpoints must use the shared handler and must not invent module-specific error envelopes.
