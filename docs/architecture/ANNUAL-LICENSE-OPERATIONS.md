# Annual license operation — vendor and Host

## Policy and boundaries

- A purchased entitlement is perpetual. Renewal is free annual validation, not a second purchase.
- The annual issuer creates a signed license and a signed cumulative revocation snapshot with the same issuance time and deadline, exactly 365 consecutive days apart.
- Only a previously authenticated, non-revoked license may enter permission-scoped read-only mode on ordinary expiry. Invalid signatures, installation mismatch, clock rollback and revoked licenses still fail closed.
- The Host remains the enforcement point. Its activation authorization is separate from the vendor signing key and must stay on the authorized Host.
- The vendor must maintain one authoritative, protected entitlement ledger and the latest signed revocation snapshot. The ledger contains no patient records or signing private keys. Protect it and the encrypted signing key with OS access controls and an independently tested backup.
- Do not use a test key or lab entitlement for commercial delivery. A key ID is a label, not cryptographic proof that a key is production-approved.

## Vendor machine only

Use the repository's existing vendor tooling, never the deployed clinic backend. The encrypted Ed25519 private key and SQLite issuance ledger must be outside the checkout. Use the existing ledger if one exists; initialization is only for a genuinely new vendor registry. The new annual tool works with an existing v3 ledger and adds its annual bundle registry transactionally.

    python -m scripts.vendor.annual_license_issuer --help

For a purchase, use the approved purchase reference, installation UUID, unique issuance request UUID, vendor key ID and explicit feature list. Select `--mode purchase`. For a renewal use the same purchase reference and same current Host installation, select `--mode renew`, and use a new request UUID. Example, with placeholders to be replaced on the authorized vendor machine:

    python -m scripts.vendor.annual_license_issuer --private-key <protected-key-path> --key-id <approved-key-id> --ledger <existing-ledger-path> --request-id <issuance-request-uuid> --installation-id <host-installation-uuid> --customer-reference <existing-purchase-reference> --mode renew --feature all --previous <latest-vendor-revocations.json> --output-dir <new-export-directory>

`--first-snapshot` is only for the first-ever vendor snapshot, not a first renewal or a fresh clinic. Always pass the latest authoritative signed snapshot otherwise. Use `--revoked-license-id` for newly approved revocations; existing revocation IDs are carried forward. The annual registry rejects older or conflicting predecessors known to the ledger. Do not issue snapshots through another process concurrently or use a stale predecessor from a clinic; independently issued snapshots must be reconciled before using this tool. Key rotation and device transfer remain separate reviewed workflows.

The passphrase is entered interactively, never in the command line. The tool registers both signed artifacts before exporting them. If export fails after registration, rerun with the original request UUID, reference, Host, mode and features to retrieve the registered pair; do not generate a new request just because a file was not exported. A conflict with an existing output file is refused rather than overwritten.

Deliver only `license.json` and `revocations.json`. Never deliver the key, passphrase, ledger or Host activation token.

## Host annual renewal

1. Confirm the installation UUID in the app and confirm that this is the current Host. Obtain the two signed files from the vendor.
2. On the Host, an authorized Windows administrator imports the signed revocation snapshot using the installed `Import-ClinicRevocations.ps1`. Stop SaadatClinicApi during approved maintenance, keep SaadatClinicPostgreSQL running, and use the exact installed script and snapshot path. The importer validates signature, monotonic version, cumulative revocations and the protected license anchor. Restart the API after successful maintenance; on failure, investigate the protected diagnostics rather than editing DB or anchor files.
3. Obtain the local Host activation authorization using the installed `Read-ClinicSetupAuthorization.ps1 -Purpose Activation` in an authorized elevated session. Do not send the token to the vendor or paste it into support logs.
4. Open renewal in the application, select license.json, enter the local Host authorization, and submit. The UI shows the signed license deadline, signed revocation deadline and the effective earliest deadline. After activation, verify a full current authorization and existing patient records; do not recreate the database.

## Production build versus lab build

`npm run dist:win` is a lab build unless `DR_RELEASE_MODE=production` is explicitly supplied. Production checks require an explicit 31,536,000-second revocation policy and verification key IDs that are not marked test/lab/dev/poc. An authorized vendor must separately verify that the public keys are the approved production keys. Only pinned offline prerequisites, policy, manifest and wheel files are packaged from the offline bundle.

The existing short-window lab Host cannot be treated as a production Host by silently replacing its protected policy. The installer deliberately refuses a mismatched existing trust policy. Use a clean isolated production-policy acceptance Host, or a separately reviewed explicit trust-policy migration. Never delete or reset the existing database, DPAPI configuration or license anchor to solve a policy mismatch.

## Acceptance required

- Run the new vendor registry and Host renewal regression tests with isolated test keys and an isolated PostgreSQL instance.
- Verify first purchase, renewal after expiration, unchanged installation identity and retained patient records, denial of writes during ordinary expiry, and refusal of stale snapshots.
- Verify the signed annual files using the actual approved vendor public policy on a separate Windows Host; check the actual import script, activation token dialog, restart and UI.
- Production signing key provisioning, actual Windows annual renewal, protected-policy migration for an existing lab Host, and code signing of the installer are not established by passing unit tests or building a lab installer.
