# Patient workspace and clinic identity — recovery and review

Status: interrupted local changes recovered; additional static-review corrections committed. **Automated tests passed on a050263; visual and functional acceptance still pending. Test packaging may proceed; do not install or release without explicit approval.**

## Provenance

- Repository: AliNaghepor/dr.saadat; integration/licensed-windows-first-run.
- Starting remote and local revision: a4dda03a35f52d705f3252cd2280a391f5011a93.
- The supplied full-index unified diff and exported new-source text contained **41 modified and 9 new files**, 50 total. Recovery commit: ac0e921c759396d6db6720fe9c17f040c96d6f62. All 41 modified Git blob SHA-1 values matched the full expected hashes. The 9 new files were reconstructed from their exported source text, with a final newline; independent original blob hashes were unavailable.
- The operator's original worktree is preserved locally. No force push, merge, CI execution, installed Host modification, live database operation or license change was performed.

## Static review corrections

- 8458c215777339aeebbe4fff44215ce510d1dfd0: independent patient-balance permission and data migration, mandatory version token on medical updates, query-level last-ten global register limits, hard denial of specified administrative and treatment mutation permissions for reception accounts.
- 955a40de178d7ecb7cf57f643554018588c7ae91: redact treatment insurance-only flags from receptionist response projections and raw snapshots from receptionist personal audit list; prevent simultaneous assignment of manager/reception roles; preserve permitted payment reads in read-only UI; add register-bound regression tests.
- 2f912f15b8cfefb370c76c921be75c750945492f: nonfinancial treatment changes preserve recorded monetary allocation and original referral snapshot; explicit financial edits use original recorded franchise or fail closed if unavailable. New services continue using current approved terms. Regression coverage added.
- dc9a558b79e63e0e17b6c31cf193884288b064ca: last-visit date summary is available to authorized receptionist directory readers without exposing historical appointment details. Regression coverage added.

## Acceptance and outstanding gaps

| Area | Source review | Acceptance pending |
|---|---|---|
| Clinic logo | Binary image stored with clinic profile in PostgreSQL; raster validation/re-encoding; profile permission and audit; header and print integration | Final real upload/remove/reload, two-client visibility, authenticated backup/restore round-trip |
| Patient directory and forms | Recovered inline RTL workspace, search, contact presentation, pagination, immutable file-number policy and demographic version validation | Final real UI/contrast/narrow viewport; older data, concurrent edits, all callers of versioned APIs |
| Medical record | Explicit confirmed-absent marker, distinct from unrecorded; mandatory update token | Migration and complete medical write/read/privacy tests |
| Referrals | Issue date, eligibility selection, expiry validation, terms version check, historical allocation correction | Real referral flows, legacy cases, concurrency and financial regression |
| Reception | Query-level global last-ten treatment-item/tender bounds before filters/pagination, today's payments, independent summary permission, flag redaction, selected permission denials | Full role matrix, real receptionist account, direct endpoint access, existing mixed-role accounts |
| Financial summary | Ledger-based balance and latest installment revision projection | Reconcile against approved debt/remaining-installment accounting rules and nonzero examples; zero balance test alone is insufficient |
| Treatment hiding | Insurance-only visibility restrictions exist | Separate hidden-from-reception flag is not present in the recovered TreatmentItem schema; do not claim independent hidden-treatment feature complete |
| Printing | Permission-scoped server projections for patient demographics, payment, referral, appointment and clinic logo | Real print preview/output; actual receipt variants, including zero receipt; printing during read-only is not enabled by the existing route allowlist |
| Reception workflows | Existing payment/treatment paths and scoped restrictions | Full zero-receipt/installment workflow, role provisioning defaults and all authorization scopes are not yet accepted |
| Windows package | Prior settings installer is installed | New Pillow==13.0.0 dependency must be bundled and verified in offline wheelhouse; no new installer built or run |

The operator reported previous interrupted-run logs: 687 backend passes, 2 skips; 229 unit, 13 component, 24 page, 11 Electron security passes; Typecheck and API build executed, Edge screenshots and LOGO ROUNDTRIP OK. These are **not independently verified against current source**, and some changes followed them. No final test execution or visual acceptance has occurred in this review. A passing test count is not evidence that all acceptance requirements are met.

## Recovered files

- `dr_saadat/apps/appointments/api/views.py` (modified)
- `dr_saadat/apps/audit/api/views.py` (modified)
- `dr_saadat/apps/clinic/logo.py` (added)
- `dr_saadat/apps/clinic/migrations/0006_clinic_logo.py` (added)
- `dr_saadat/apps/clinic/models/profile.py` (modified)
- `dr_saadat/apps/clinic/profile_views.py` (modified)
- `dr_saadat/apps/clinic/tests/test_profile_settings.py` (modified)
- `dr_saadat/apps/finance/application/cashbox.py` (modified)
- `dr_saadat/apps/finance/application/patient_summary.py` (added)
- `dr_saadat/apps/finance/migrations/0007_payment_history.py` (added)
- `dr_saadat/apps/finance/tests/test_cashbox_api.py` (modified)
- `dr_saadat/apps/identity/api/views.py` (modified)
- `dr_saadat/apps/identity/application_reception.py` (added)
- `dr_saadat/apps/identity/infrastructure/authentication.py` (modified)
- `dr_saadat/apps/insurance/api/referral_serializers.py` (modified)
- `dr_saadat/apps/insurance/api/referral_views.py` (modified)
- `dr_saadat/apps/insurance/application/referrals.py` (modified)
- `dr_saadat/apps/insurance/migrations/0012_referral_issued_on.py` (added)
- `dr_saadat/apps/insurance/models.py` (modified)
- `dr_saadat/apps/insurance/tests/test_referrals.py` (modified)
- `dr_saadat/apps/patients/api/printing.py` (added)
- `dr_saadat/apps/patients/api/serializers.py` (modified)
- `dr_saadat/apps/patients/api/urls.py` (modified)
- `dr_saadat/apps/patients/api/views.py` (modified)
- `dr_saadat/apps/patients/migrations/0007_patient_confirmed_absent.py` (added)
- `dr_saadat/apps/patients/models/patient.py` (modified)
- `dr_saadat/apps/patients/tests/test_api.py` (modified)
- `dr_saadat/apps/treatments/api/serializers.py` (modified)
- `dr_saadat/apps/treatments/api/views.py` (modified)
- `dr_saadat/apps/treatments/application/commands.py` (modified)
- `frontend/src/api/client.ts` (modified)
- `frontend/src/api/insurance.ts` (modified)
- `frontend/src/api/patients.ts` (modified)
- `frontend/src/api/settings.ts` (modified)
- `frontend/src/api/treatments.ts` (modified)
- `frontend/src/components/layout/Header.tsx` (modified)
- `frontend/src/index.css` (modified)
- `frontend/src/pages/ApiPatientPaymentPanel.tsx` (modified)
- `frontend/src/pages/ApiPatientsPage.test.tsx` (modified)
- `frontend/src/pages/ApiPatientsPage.tsx` (modified)
- `frontend/src/pages/ApiSettingsPage.tsx` (modified)
- `frontend/src/pages/ApiTreatmentSessionsPanel.tsx` (modified)
- `frontend/src/pages/PatientPrint.tsx` (added)
- `frontend/src/pages/PatientRecordWorkspace.tsx` (modified)
- `frontend/src/pages/PatientsPage.tsx` (modified)
- `frontend/src/utils/patientDisplay.ts` (modified)
- `pyproject.toml` (modified)
- `scripts/offline-runtime-requirements.txt` (modified)
- `tests/test_audit_api.py` (modified)
- `tests/test_license_read_only.py` (modified)

## Additional review files

- `dr_saadat/apps/audit/api/views.py` (modified)
- `dr_saadat/apps/finance/application/cashbox.py` (modified)
- `dr_saadat/apps/finance/migrations/0008_patient_summary_read.py` (added)
- `dr_saadat/apps/finance/tests/test_cashbox_api.py` (modified)
- `dr_saadat/apps/identity/api/management_views.py` (modified)
- `dr_saadat/apps/identity/application_reception.py` (modified)
- `dr_saadat/apps/identity/infrastructure/authentication.py` (modified)
- `dr_saadat/apps/patients/api/printing.py` (modified)
- `dr_saadat/apps/patients/api/views.py` (modified)
- `dr_saadat/apps/patients/tests/test_api.py` (modified)
- `dr_saadat/apps/treatments/api/serializers.py` (modified)
- `dr_saadat/apps/treatments/api/views.py` (modified)
- `dr_saadat/apps/treatments/application/commands.py` (modified)
- `dr_saadat/apps/treatments/tests/test_api.py` (modified)
- `frontend/src/pages/ApiPatientsPage.tsx` (modified)
- `frontend/src/pages/PatientRecordWorkspace.tsx` (modified)

## Next gate

Preserve the local worktree in the existing patients-review directory, fetch the exact integration revision and verify source integrity. Run the full isolated PostgreSQL test suite with migration consistency (scripts/test-backend-local-windows.ps1 and a separate user-owned PostgreSQL bin directory), frontend typecheck/unit/component/page tests, lint, production API build and desktop security tests. Use only test-only keys and data. Validate the final visual and backup evidence, fix failures, and rerun affected gates. Keep the existing installation untouched until the operator explicitly authorizes upgrade. No installer is authorized at this gate.

Known remaining boundaries are listed above; do not report complete module or production readiness prematurely.

## Windows operator verification — a050263

The operator confirmed the original local changes were stashed and the recovered tracked files matched their local hashes before switching to 83335ad. On this application revision, TypeScript, 229 unit tests, 13 component tests and production API build succeeded. The page-test loader originally failed because the ClinicContext mock omitted useClinicOptional. Commit c30da8b corrected only the test mock; the rerun passed all 25 page tests. ESLint: 0 errors, 131 warnings (including hook dependency warnings in changed pages, not fully resolved). Electron security: 11 passed.

The first isolated PostgreSQL run on c30da8b had 693 passed, 3 failed, 2 skipped. The failed fixtures omitted mandatory card_amount_rial or the current patient/medical version header. Commit a050263 updated only those test fixtures to use existing API contracts, without removing assertions or weakening application checks. The rerun on a050263 reported **696 passed, 2 skipped, 0 failed in 120.26 seconds**, and migration consistency reported no changes detected. The skips cover non-Windows guards. Temporary PostgreSQL stopped normally. Combined observed passing tests across unchanged application source: 974 (696 backend + 229 unit + 13 component + 25 page + 11 Electron security). Not all test suites were rerun on the same commit, but intervening commits affected only test files.

Pillow 13.0.0 and waitress 3.0.2 installed in a separate test dependency directory. The old offline installer wheelhouse needs the compatible Pillow wheel before a new package can be built. Next gate: build a test-only package from a050263 or a documentation-only descendant, using a local copy of the previous public license policy and offline artifacts; check the complete offline dependency resolution, rebuild and verify the backend wheel/manifest and API frontend, record installer SHA-256. Do not run installer or modify live services, data, license or keys. Outstanding functional gaps in the table above remain open, particularly independent hidden-treatment flag, zero receipts/installment flows, nonzero financial-summary reconciliation, role acceptance, real printing and final backup/restore and multi-client visual validation. No production release is approved.

## Frontend cleanup and packaging risk — verified through 592cc06

- The Windows operator verified frontend typecheck, 229 unit, 13 component and 25 page tests, and zero ESLint errors/warnings on 592cc06. The API build passed on 56e7e8b; the subsequent changes were confined to test files and a test-only declaration. Earlier 131 lint warnings were addressed without disabling rules. All 23 deprecated namedExports calls in six test files were migrated. Node 26.13.1 passes these tests with the compatibility declaration for the pinned Node 22 types. Six experimental module-mocking warnings remain; they are not suppressed.
- The operator previously built an offline package on the a050263 application source; it is now stale and not approved for installation. The Pillow wheel was included. Rebuild only after the remaining acceptance gates.
- The earlier desktop audit without dev dependencies reported zero findings; this is not a statement that Electron itself is free of vulnerabilities. The full audit reported ten moderate entries in the build toolchain associated with GHSA-c6wh-w8c3-cv3g (glob <=14.0.5; patched 14.0.6). Upstream advisory: https://github.com/advisories/GHSA-c6wh-w8c3-cv3g. A forced major override or automatic downgrade of electron-builder is not approved.
- This follow-up adds a fail-closed check for braces in the release root, desktop directory and working directory, including real paths, and four regression tests. This is limited defense in depth against the reported path trigger, not a dependency fix or comprehensive artifact security review. It does not remove audit findings. Frontend lint now rejects warnings by default. Local execution of the new security tests is pending.
- Outstanding: independently verify current compatible stable packaging dependencies, Electron runtime advisories and final package contents; unsigned installer remains a release limitation. No changes to the production database, installed software, license or keys. Resume functional patient acceptance after this gate; the earlier table remains open.

## Packaging follow-up — a6ef87b

Operator confirmed strict lint passed and 15/15 desktop security tests passed, including four build-path tests. Across verified revisions with unchanged backend, the recorded total is 978 passing tests (696 backend, 267 frontend, 15 desktop). Full desktop npm audit still reports ten moderate entries for the glob advisory; the build-path guard does not resolve dependency audit findings. Operator npm registry results show Electron stable 45.7.0 and electron-builder v26 26.18.1 (latest tag 26.18.0, next 27.0.0-alpha.17). Electron's official release listing confirms 45.7.0. This follow-up pins Electron 45.7.0 as a candidate, retains builder 26.18.1 and existing overrides. No forced downgrade, prerelease, or blanket glob override. The desktop lockfile is not present in the remote tree; regenerate from the existing local lock, inspect changes and validate installation in the build worktree before recording it. Check exact glob/asar/rimraf dependency versions and constraints before further remediation. New Electron runtime and packaging compatibility remain unverified. Do not install on the live Host. Functional patient acceptance remains pending.
