# SEC-10 — Archived patient access control (superseded)

> Historical implementation note only. On 2026-12-01 the product owner made a binding decision that patient archiving must not exist for any role. The archive permission, model field, endpoint, filters, and archive-specific visibility rules are being removed under PAT-23. This document no longer defines product behavior or acceptance criteria.


Status: implementation on branch; local verification pending.

## Finding

The patient list excluded archived records, but UUID-addressed detail, medical-data, and history endpoints queried by primary key alone. A user with ordinary patient read/update permissions could therefore bypass the archive-list restriction by calling an endpoint directly with a known patient UUID. The same issue allowed medical writes against archived records.

## Enforcement

- A shared patient queryset excludes archived records unless the actor has the existing `patients.archive` permission.
- Patient detail reads, patient updates, medical reads/writes, organization history, and primary-doctor history all use that shared visibility rule.
- The patient list accepts `include_archived=true` only for actors with `patients.archive`; archived records remain excluded by default.
- Unauthorized direct access returns 404, avoiding disclosure that an archived patient UUID exists.
- The shared visibility queryset intentionally does not join the organization table when used with `select_for_update`, avoiding unnecessary related-row locks.

## Regression coverage

- Six direct endpoint cases cover detail GET/PATCH, medical GET/PUT, organization history, and primary-doctor history.
- A positive test proves archive-authorized users can retrieve an archived record.
- A list test proves archive visibility is opt-in and denied without `patients.archive`.
- Tests assert rejected write attempts do not mutate the archived patient.

## Scope

This closes the archive-visibility bypass. It does not claim per-doctor patient ownership or multi-clinic tenant isolation; this installation remains single-clinic per database. Other object-reference and IDOR checks remain part of SEC-11.

No model/schema changes or migrations are required.
