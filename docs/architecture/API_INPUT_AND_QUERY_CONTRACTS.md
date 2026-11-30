# API input, filtering, ordering, and pagination contracts

- **Status:** Implemented baseline for CORE-10 and CORE-11
- **Scope:** Shared DRF primitives and global API defaults. Domain endpoints must opt into explicit serializer and field allowlists.

## Strict input serializers

All request serializers for domain commands should inherit from \`StrictSerializer\` or \`StrictModelSerializer\` in \`dr_saadat.apps.core.api.serializers\`.

- Unknown input keys are rejected with a field-level validation error using code \`unknown\`.
- Read-only fields supplied by a client are rejected rather than silently ignored.
- Only declared writable fields are accepted.
- Nested serializers must also use one of the strict bases; strictness is intentionally explicit at every nested boundary.
- Do not use unrestricted \`JSONField\` payloads for command input without a separately documented schema and validation contract.
- Custom validators must not echo raw submitted values in error messages.

This prevents silent mass assignment and catches client/server contract drift. It does not replace object-level authorization or business-rule validation.

## Query parameter contract

The global query backends are:

1. \`AllowlistedFilterBackend\`
2. \`AllowlistedOrderingFilter\`

Only these shared query parameters are reserved:

- \`page\`
- \`page_size\`
- \`ordering\`
- \`format\`

Any other query parameter must be declared by the view in \`filter_fields\`, a mapping from public query name to a direct model field name. The backend applies exact matching only; relation traversal and lookup suffixes are rejected. Repeated and empty parameters are rejected. Filter values are passed as values to the ORM, never interpolated into SQL.

Do not expose sensitive fields (for example national identifiers, credentials, medical details, internal flags, or financial internals) through \`filter_fields\`.

## Ordering contract

Each list view must declare an explicit \`ordering_fields\` allowlist. Client-provided ordering terms outside that allowlist are rejected. Comma-separated ordering is supported, with a leading minus sign for descending order. Duplicate, empty, and malformed terms are rejected.

A primary-key tie-breaker is appended automatically when the requested/default ordering does not already include it. If no view default is configured, primary-key ascending order is used. This makes page boundaries deterministic when values in the requested sort field are equal.

Never expose arbitrary ORM expressions, relation traversals, or sensitive fields as client ordering options.

## Pagination contract

The global page-number paginator uses:

- Default page size: 20
- Maximum page size: 50
- Query parameter: \`page_size\`
- Page parameter: \`page\`

A requested page size above 50 is capped at 50. Zero, negative, and non-integer page sizes return a standard validation error. Repeated query parameters are rejected.

Pagination applies to collection endpoints only. Endpoints that intentionally return a bounded singleton or non-collection response should document why they opt out.

## Error behavior

All input/query contract violations use the shared API error envelope. Unknown serializer fields use validation detail code \`unknown\`; invalid filter/order/page-size parameters use stable field-level validation details. See [API_ERROR_CONTRACT.md](API_ERROR_CONTRACT.md).

## Verification

Tests cover strict serializer and model-serializer inputs, read-only field rejection, exact filter allowlists, repeated/unknown query parameters, ordering allowlists and primary-key tie-breakers, and page-size bounds.
