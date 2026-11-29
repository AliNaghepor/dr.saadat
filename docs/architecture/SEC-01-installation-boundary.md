# SEC-01: Installation and clinic data boundary

- **Status:** Installation identity, atomic provisioning, deletion protection, and readiness enforcement implemented; local verification required.
- **Scope:** One clinic per installation and one PostgreSQL database per installation.

## Decision

A deployed DR database is provisioned for exactly one installation and one clinic. The database boundary is the tenant/security boundary. The initial product does not support multiple clinics in one database.

The `clinic.Installation` table permits **at most one** row: PostgreSQL uniqueness and check constraints prevent a second row or a different singleton key. A PostgreSQL `BEFORE DELETE` trigger also rejects deletion through both model-instance and queryset operations, so application-level callers cannot accidentally remove the installation identity. Provisioning creates the installation and its `ClinicProfile` atomically. The database cannot guarantee that a profile exists for every installation; readiness now enforces this operationally by returning HTTP 503 until both the installation and its clinic profile exist. `clinic.ClinicProfile` is a one-to-one profile owned by the installation and contains the clinic's human-readable identity and timezone.

## Data isolation

- Business records belong to the installation's database; they do not carry a redundant `clinic_id` tenant column.
- A client never connects directly to PostgreSQL. All reads and writes pass through the authenticated Host API.
- Each standalone, LAN Host, or dedicated-server deployment must be provisioned with its own database and installation identity.
- A database backup/restore preserves the installation UUID and clinic profile.
- Copying a database to a different clinic is not an ordinary tenant switch; it requires an explicit controlled installation/restore workflow.

## Scope of this foundation

Implemented fields: installation UUID, an at-most-one-row database constraint, clinic name, responsible doctor name, address, phone number, and IANA timezone. Atomic provisioning, database-level deletion protection, and automated readiness enforcement are implemented. The liveness endpoint remains independent of database readiness so process health can be monitored while the service is awaiting provisioning. Full startup/shutdown lifecycle coverage remains part of CORE-15.

Logo storage, print header, receipt configuration, list settings, and user preferences remain owned by later documents/settings work. No filesystem path is stored in this model.

## Future multi-clinic support

Multiple clinics in one database are out of scope. Supporting them requires a separate ADR, tenant-key constraints on every tenant-owned record, explicit cross-tenant authorization rules, and PostgreSQL isolation tests. A clinic foreign key added only to selected tables is not sufficient.
