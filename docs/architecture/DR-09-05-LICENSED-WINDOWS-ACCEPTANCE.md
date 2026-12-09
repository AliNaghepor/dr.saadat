# Licensed Windows first-run — local acceptance and release gates

Scope: integration/licensed-windows-first-run. Implementation is not an acceptance result.
Never run a migration or destructive restore against the only copy of clinic data.

## Explicit release inputs

- Vendor public key set, approved clock tolerance and maximum revocation
  lifetime of 365 days (31,536,000 seconds) for full-year offline operation in artifacts/offline/license-policy.json. No private key in the bundle.
- A signed current revocation snapshot from the vendor, including an empty
  initial list when applicable. It is an operational input, not a bypass.
- A separately issued signed license bound to the permanent installation UUID.
- A disposable PostgreSQL test database distinct from the installed clinic database.
- A verified backup and approved downtime for migration of existing installations.

## Acceptance matrix

| ID | Scenario | Required evidence |
| --- | --- | --- |
| L01 | Build after changing backend and frontend | Refreshed wheel, verified manifest, API-mode frontend, new installer digest |
| L02 | Fresh Host install offline | Services ready, protected configuration and external anchor present |
| L03 | No revocation snapshot | Public diagnostics available, protected API denied |
| L04 | Import current signed snapshot | Import success, recorded version/digest, no commercial entitlement granted |
| L05 | Wrong signature, stale version, expired snapshot | Import rejected; last accepted snapshot retained |
| L06 | Activate signed license | Installation-bound artifact accepted; wrong installation rejected |
| L07 | Revocation after activation | Protected endpoints deny access; old signed snapshot cannot restore access |
| L08 | First manager setup | License required, setup authorized exactly once, ordinary clinic role, no superuser |
| L09 | Repair and reboot | Permanent installation identity, users, data, license state and anchor preserved |
| L10 | Restore older database alone | Anchor mismatch denies protected access |
| L11 | Existing pre-license Host migration | Independently verified backup, original encrypted config retained, existing users unchanged |
| L12 | Client mode | No Host secrets or database installed; Host remains sole authority |
| L13 | Manager password recovery | Scoped signed authorization only, original role unchanged, no replay |
| L14 | Ordinary offline expiry at 365 days | Permission-scoped read-only access and approved backup; no business writes; annual revalidation without repurchase (implementation pending) |
| L15 | Failure during cross-resource write | Fail closed; do not silently regenerate or reset anchor |
| L16 | Uninstall without purge | Data and licensing state retained; unrelated software untouched |

| L17 | Concurrent transfer approvals | One source cannot obtain conflicting destination/archive approvals; failed export retries the original valid approval |
| L18 | Expired transfer approval | Same scope may be renewed after new documented review; different scope remains denied |

All rows remain pending until supported by actual logs/results.

## Transfer requires vendor approval; implementation remains blocked

The signed transfer verifier checks scope and both source/destination identities.
It does not prove that the source has stopped operating. A signed revocation
snapshot can be delivered to a source, but an offline source that has not
received it can continue within the previously authorized validity window.

Do not expose an automatic transfer redemption endpoint, edit the installation
UUID, reset an anchor, or promise immediate offline revocation. A vendor-side restore-approval ledger now records immutable transfer scopes and signed approvals before export. The supported issuer now records purchase, renewal and transfer in the same ledger. Host-side consumption, production cutover and recovery testing remain required.
Owner approved immediate disaster transfer with explicit vendor approval.
The shared issuance ledger requires a reviewed support-case reference and a
current signed revocation snapshot covering every outstanding source license
before early transfer. The registry retires the source and refuses further
renewals. An offline source may still run until its authorization expires
or it receives the revocation; immediate remote retirement is not guaranteed. The vendor must retain authoritative issuance
history and prevent concurrent issuance for the same entitlement.

## Remaining production blockers

- Implement the approved perpetual purchase, 365-day offline policy and permission-scoped read-only/backup mode; finalize technical clock tolerance, retirement and recovery procedures.
- Complete authorized recovery operator workflow and replay protection across
  restoration of older backups, including external-anchor reconciliation.
- Review licensing entitlement enforcement for every protected API module.
- Review installer paths, ACLs, schema migrations and source compatibility.
- Run automated tests and real Windows acceptance before merging or shipping.
- Code signing and verified release distribution remain separate release gates.

A LocalMachine DPAPI key, ACL and external authenticated anchor protect against
ordinary users and independent database rollback. They do not establish
tamper-proof enforcement against an administrator who can replace the entire
operating system, executable and security files.

## Immediate next gate

Run isolated backend tests, frontend typecheck/build and installer syntax checks on the integration branch before enabling any production restore. No source changes have passed local acceptance yet. The real Windows install, recovery rehearsal, durable one-time transfer consumption and production restore remain release blockers.
