# TRM-01/12 — Dental chart and treatment records

## Scope

This bounded context implements the clinical dental chart and treatment record workflow. It does not create invoices, payment ledger entries, insurance claims, or tariff administration. Tariff and insurance identifiers are external UUID references until those bounded contexts are implemented.

## Tooth catalog and notation

- The catalog is seeded with all 52 permanent and deciduous teeth.
- FDI is the canonical stored identifier. The API never changes stored tooth identity when a user changes display preference.
- Palmer notation is derived from the FDI quadrant and position. Deciduous teeth use A–E; permanent teeth use 1–8.
- Each user can store an independent FDI/Palmer display preference. The default is FDI.
- Tooth names and quadrant metadata are returned with both notations.

## Patient tooth chart

- Each patient's whole-tooth status is a separate clinical record keyed by patient UUID and catalog tooth.
- Each anatomical surface (mesial, distal, occlusal, buccal, lingual, palatal, incisal, or facial) has an independent patient-specific status record; a surface status never overwrites the whole-tooth status or another surface.
- Status options include healthy, caries, restored, crowned, root-canal-treated, missing, extracted, implant, fractured, and under observation.
- A tooth without a recorded clinical status is returned as `unrecorded`; no false clinical state is inserted.
- Registering a treatment item does not automatically alter the patient's tooth status.
- Whole-tooth and per-surface status changes create append-only history with old/new values, actor, timestamp, date, and note. Surface changes are validated against the tooth's anterior/posterior and upper/lower anatomy.
- Patient charts have no archive state; read/write access is governed only by the relevant patient and treatment permissions.

## Treatment sessions and items

- A treatment session belongs to one active patient, can reference a matching appointment, and receives a sequential `TR-000001`-style number under a database row lock.
- A session can contain multiple treatment items. An item can cover multiple teeth and multiple surfaces per tooth.
- FDI remains canonical in the database; item responses include both FDI and Palmer identifiers.
- Surface validation distinguishes anterior/posterior and upper/lower anatomy: incisal/occlusal, facial/buccal, and palatal/lingual are not interchangeable.
- Treatment items store immutable name/code/price snapshots, optional tariff UUID, optional insurance alternative UUID and snapshot, doctor, optional active assistant user, discount amount/reason, and patient/insurance shares.
- Manual treatment is represented by a null tariff UUID with the same required name and price snapshots.
- Price and tariff snapshots cannot be changed through the item update API. A correction should be represented by a new item, not by rewriting the original snapshot or tooth links.
- Discount cannot exceed the snapshot price and requires a reason. Patient and insurance shares cannot exceed the net price.
- Treatment item and session status changes are validated as state transitions. Completion requires the separate `treatments.approve` permission and all items to be closed.
- There are no hard-delete endpoints for sessions, items, tooth links, or clinical tooth status.

## History, permissions, and boundaries

- Session, item, and patient-tooth-status changes retain before/after snapshots, actor, and timestamp.
- Dedicated permissions are used for treatment read/create/update/approval, treatment history, and tooth-chart read/manage. Patient data access also requires `patients.read`.
- All existing patients participate in ordinary treatment queries. Clinical read, update, and approval operations remain controlled by their dedicated permissions and treatment lifecycle.
- Patient, doctor, assistant, appointment, tariff, and insurance references are validated through their owning bounded-context contracts or stored as scalar identifiers. No cross-module ORM foreign keys were added.

## API

- `GET /api/v1/treatments/teeth/`
- `GET/PUT /api/v1/treatments/preferences/dental-notation/`
- `GET/POST /api/v1/treatments/sessions/`
- `GET/PATCH /api/v1/treatments/sessions/{session_id}/`
- `GET/POST /api/v1/treatments/sessions/{session_id}/items/`
- `PATCH /api/v1/treatments/items/{item_id}/`
- `GET /api/v1/treatments/sessions/{session_id}/history/`
- `GET /api/v1/treatments/patients/{patient_id}/tooth-chart/`
- `PATCH /api/v1/treatments/patients/{patient_id}/teeth/{fdi_code}/status/`
- `PATCH /api/v1/treatments/patients/{patient_id}/teeth/{fdi_code}/surfaces/{surface_code}/status/`
- `GET /api/v1/treatments/patients/{patient_id}/teeth/{fdi_code}/surfaces/{surface_code}/history/`
- `GET /api/v1/treatments/patients/{patient_id}/teeth/{fdi_code}/history/`

## Verification status

Per-surface status persistence, chart projection, permission enforcement, and per-surface history are implemented in the follow-up change. Focused API tests are added but still require local execution; migration application and migration-drift checks are pending.

Implementation and regression tests are on branch `feature/TRM-01-12-dental-chart-treatment`. Local Ruff, mypy, Django checks, migration-drift checks, and pytest are pending. The migration file is committed to the branch but has not been executed against any database.
