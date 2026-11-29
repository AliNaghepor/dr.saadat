# Structured logging and sensitive-data policy

- **Status:** Implemented baseline for CORE-09
- **Output:** One JSON object per log record, written to standard error/output through Django's console handler.
- **Scope:** Application and Django log records handled by the configured root console handler.

## JSON contract

Each record contains only this fixed field allowlist:

| Field | Meaning |
|---|---|
| `timestamp` | UTC ISO-8601 timestamp with millisecond precision |
| `level` | Standard logging severity |
| `logger` | Logger name |
| `message` | Formatted message after credential redaction |
| `request_id` | Active request UUIDv4, or `unavailable` outside a request |

The formatter does not serialize arbitrary `LogRecord` attributes, exception text, traceback frames, stack information, request objects, or process environment values. This is an output allowlist, not permission to put sensitive information in a log message.

## Sensitive-data rules

- Never log patient names, national identifiers, contact details, medical history, clinical notes, appointment details, payment data, passwords, tokens, cookies, signing keys, or request/response bodies.
- Prefer stable event names and non-sensitive operational metadata. Log identifiers only when the relevant data classification and access policy explicitly permit them.
- Unexpected API exceptions log only the exception class and request ID; exception messages and tracebacks are not emitted.
- The formatter redacts common credential forms in messages: PostgreSQL URL user-info, password/secret/token/API-key/authorization key-value assignments, and Bearer tokens.
- Redaction is defense in depth, not a substitute for safe logging at the call site. It cannot reliably identify arbitrary patient or business data.
- Do not attach raw exception objects or sensitive values as structured extras. The formatter intentionally ignores extra record attributes.

## Request correlation

The formatter reads the active request ID from the request-scoped context variable. The middleware resets that context after every request, including exceptional paths. Logs outside a request use the literal value `unavailable`.

## Operational guidance

- Keep log access restricted to authorized operators and apply retention appropriate to the deployment.
- Local standalone deployments may write to the console captured by the host service manager; LAN/server deployments may forward JSON records to an approved log collector.
- Do not enable verbose SQL logging or HTTP body logging in production.
- Any future formatter field requires a documented data-classification review and tests proving that secrets and patient data cannot enter it.

## Verification

Tests cover JSON shape, request-ID propagation, missing request context, credential redaction, and omission of exception tracebacks and arbitrary extra fields.
