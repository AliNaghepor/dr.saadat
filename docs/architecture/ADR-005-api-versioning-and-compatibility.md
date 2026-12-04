# ADR-005: URL-based API versioning and compatibility policy

- **Status:** Accepted
- **Date:** 2026-12-05
- **Related:** ADR-001, API_VERSIONING.md, OPENAPI.md

## Context

The public API currently exposes a single major version under `/api/v1/`. The schema is generated from Django routes and may be used by independently deployed clients. Breaking changes to clinical, identity, or financial operations can strand installed clients or alter sensitive workflows.

## Decision

- Use major-version URL prefixes. The current supported prefix is `/api/v1/`.
- Keep the path prefix as the sole authoritative version selector; do not introduce header or query-string version selectors.
- Keep compatible additive changes within the current major. Changes to operation behavior, validation, authorization, error contracts, field types/meaning, or other client-visible breaking semantics require a new major prefix.
- A new major must have its own URL configuration, OpenAPI contract, and compatibility tests before release.
- Normal retirement of an older major requires at least 12 months of support after the successor reaches general availability. Any shorter emergency window requires a documented product-owner decision.
- Deprecation must be announced with migration guidance and standardized `Deprecation` and `Sunset` response headers when a sunset date is set.

## Consequences

- Existing v1 clients have a stable compatibility boundary.
- The project avoids ambiguous version selection and accidental behavior changes hidden behind the same URL.
- There is no v2 implementation or v1 deprecation schedule at this time.
