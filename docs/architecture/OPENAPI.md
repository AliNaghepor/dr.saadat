# OpenAPI schema and API documentation

- **Status:** Implemented baseline for CORE-12
- **Generator:** drf-spectacular 0.30.0 (pinned in `pyproject.toml`)
- **Format:** OpenAPI 3.0.3
- **Scope:** Only routes registered in Django URL configuration are included.

## Endpoints

- `GET /api/schema/` — machine-readable OpenAPI schema (JSON or YAML).
- `GET /api/docs/` — Swagger UI backed by the generated schema.

The schema and Swagger UI are public because they expose API contract metadata, not patient data. This does not make business endpoints public. Each endpoint must declare its own authentication and permission policy.

## Generate and validate

From the repository root with the development environment configured:

```powershell
python manage.py spectacular --file openapi.yml
python manage.py spectacular --validate --file openapi.yml
```

The validation command is part of the automated test suite and CI. Do not commit generated schema output unless a later release/distribution requirement explicitly calls for a checked-in artifact.

## Endpoint authoring rules

- Every APIView must declare an explicit `@extend_schema` contract, including a stable `operation_id`, tag, summary, and response serializers.
- The schema post-processing hook adds the shared sanitized `ApiErrorEnvelope` to the standard error status codes for every `/api/v1/` operation, while preserving operation-specific response descriptions and headers. `X-Request-ID` is documented on every response and `Retry-After` on rate-limit responses.
- Request serializers and response serializers must describe the actual runtime contract; do not add speculative fields or endpoints.
- Keep operation IDs unique and stable because generated clients may depend on them.
- Query parameters, pagination limits, and ordering/filter allowlists must match the runtime behavior documented in `API_INPUT_AND_QUERY_CONTRACTS.md`.
- Never include credentials, signing keys, real patient data, or internal infrastructure secrets in schema descriptions or examples.

## Verification

`tests/test_openapi.py` verifies that the public schema endpoint emits the pinned OpenAPI version, documents the registered liveness/readiness operations and their response codes, and that drf-spectacular's schema validation command can generate a valid schema file.
