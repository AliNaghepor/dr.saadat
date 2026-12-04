# API versioning and backward-compatibility policy

- **Status:** Accepted for the current v1 API
- **Applies to:** Public HTTP endpoints and generated OpenAPI contracts

## Version identity

- The major API version is part of the URL path: `/api/v1/`.
- Every business endpoint must live below a versioned prefix. The schema and documentation endpoints are tooling endpoints, not business API operations.
- The current and only supported API major is v1. The OpenAPI document describes the registered v1 routes.
- The URL path is the authoritative version identity. The project does not enable a second, competing DRF header/query version selector.
- A new incompatible major is introduced under a new prefix (for example, `/api/v2/`) and is routed to its own URL configuration. Existing v1 routes are not silently repointed.

## Changes allowed within a major version

The following are compatible only when existing client behavior remains valid:

- Add a new endpoint without changing existing endpoints.
- Add an optional request field with a documented default that preserves existing behavior.
- Add an optional response field that existing clients can ignore.
- Add a new optional query parameter without changing the meaning of existing parameters.
- Add a new response representation only when content negotiation remains explicit and existing defaults do not change.

Treat closed enumerations as closed contracts: adding an enum value may break exhaustive clients and requires compatibility review. Do not assume that a syntactically additive schema change is behaviorally compatible.

## Breaking changes

A new major version is required for changes that can invalidate an existing client, including:

- Removing or renaming an endpoint, field, operation ID, or enum value.
- Changing a field's type, meaning, nullability, requiredness, or default in a way that changes existing behavior.
- Changing validation rules, pagination/filter/order semantics, status codes, error envelope, authentication, permission requirements, or resource-scope behavior.
- Changing a successful operation into a different side effect or transaction contract.

Security fixes may be applied to an existing major when necessary. If a security fix changes behavior for existing clients, document the impact and migration guidance.

## Deprecation and support

- Do not deprecate an endpoint merely because a replacement exists. The replacement must be available and documented first.
- A normal major-version retirement requires at least 12 months of support after the successor major reaches general availability. A shorter period is allowed only for a documented security, legal, or operational emergency approved by the product owner.
- Announce deprecation in release notes and migration documentation. Deprecated responses must include the standardized `Deprecation` response header and a `Sunset` date when a retirement date is set.
- Publish a migration guide that maps old operations/fields to their replacements and includes client test guidance.
- Keep the old major operational during its announced support window. Do not remove it based only on low traffic or an internal release date.
- Record the deprecation decision, owner, announcement date, sunset date, and support exception in an ADR or release record.

## Contract verification

- CI generates and validates the OpenAPI schema.
- Tests assert that all generated business API paths remain under `/api/v1/` until a separately reviewed major version is introduced.
- Operation IDs are stable and unique within a version; generated clients may rely on them.
- Changes to an existing operation must include a compatibility review and tests for old request/response behavior.
- When v2 is introduced, add explicit v1 and v2 contract tests and separate schema documentation before any v1 deprecation begins.

## Current state

There is no v2 implementation and no v1 deprecation schedule. This policy does not claim that a second major version is currently supported.
