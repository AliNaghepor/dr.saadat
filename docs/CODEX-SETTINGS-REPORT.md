# Settings recovery and acceptance review

Status: implementation recovery and static review complete for the changes listed below. **Final local execution and operator acceptance pending. Not a release or production-readiness approval.**

## Provenance

- Original remote and local base: `9b5891bb32239122a3c1275d2fce94a5053f0f7c`.
- The interrupted local work had 30 modified tracked files, 7 new source/test files, no staged changes. The supplied unified diff and exported new-file text were recovered without running Codex again.
- Recovery commit: `ab2046be47b9ed8d654730cf59735871872b6647`. GitHub comparison returned exactly 30 modified and 7 added files. All 30 modified blob hash prefixes matched the original diff. Seven new files were reconstructed from their exported source text with a single trailing newline; their original independent blob hashes were not supplied.
- Subsequent static-review fixes: `507662e103318a5ef1fb2f562397a1661d8d8081` (permission reason allowlist, account lock order/recheck, error display) and `8fd2c1a518cd8207ed4c1f1baea7d06633f4565c` (doctor schedule editor and tests).
- No merge to main, GitHub Actions, live database operation, license modification, installer run or local worktree mutation was performed during this review.

## Acceptance matrix

| Area | Source status | Remaining verification |
|---|---|---|
| Clinic identity, catalog options and organizations | Connected to Host APIs | Real create/edit, persisted values, role restrictions, visual acceptance |
| Doctors | Inline settings editor; active choices and disabled historical associations | Real create/edit and patient integration |
| Personal theme / FDI / Palmer | Authenticated account-specific API, theme migration, audit events | Two-account and two-client login/reload; actual dental chart and printing |
| Calendar | Signed ZIP package import and month view, missing package distinguished from no holidays | Valid and tampered package, configured trusted public signing key |
| Appointment policy | Existing global policy API; full weekly doctor editor and dated exceptions added | Real schedule reads/writes, conflicts, historical data, exception lifecycle, visual review |
| Backup | Read-only inventory of archive count and modification date; no claim of integrity or restore | Actual approved backup and restore rehearsal; production restore is not implemented here |
| Users, roles and permissions | Advisory transaction lock on administration, last-manager safeguard, target scope, lock order, forced password change | Full backend regression and concurrency tests; role templates and all receptionist row/action scopes require separate acceptance |
| Read-only license | Preference and calendar reads allowlisted; mutation restrictions remain on server | Real expired-license tests for all relevant endpoints and UI |
| Patient integration | Historical inactive choices retained, file-number migration retained | Isolated migration of representative old data; uniqueness, UUID and relations |
| Errors and visual behavior | Structured error formatting; navy light palette; inline settings editors | Real RTL, keyboard accessibility, contrast, viewport and Windows review |

## Test evidence

The user reported previous interrupted-run counts: backend 686 passed / 2 skipped; frontend 229, component 13, page 22 passed. These counts are **not independently verified against the current commit**. No new test execution was performed by the reviewer in this session. Final results, failures, skips, lints, production build and visual/installer evidence must be recorded from the current revision. Added tests are not evidence of passing tests.

No production data or secrets were needed for the reconstruction. Existing production signing-key, installer signing, and production restore requirements are not resolved by settings work.

## Recovered paths

- `dr_saadat/apps/backup/restore_rehearsal.py` (modified)
- `dr_saadat/apps/backup/status.py` (added)
- `dr_saadat/apps/clinic/license_middleware.py` (modified)
- `dr_saadat/apps/clinic/profile_views.py` (modified)
- `dr_saadat/apps/clinic/tests/test_profile_settings.py` (modified)
- `dr_saadat/apps/identity/api/management_views.py` (modified)
- `dr_saadat/apps/identity/api/preferences.py` (added)
- `dr_saadat/apps/identity/api/urls.py` (modified)
- `dr_saadat/apps/identity/api/views.py` (modified)
- `dr_saadat/apps/identity/migrations/0005_profile_preferences.py` (added)
- `dr_saadat/apps/identity/models/profile.py` (modified)
- `dr_saadat/apps/identity/tests/test_settings_security.py` (added)
- `dr_saadat/apps/organizations/tests/test_api.py` (modified)
- `dr_saadat/apps/patients/api/serializers.py` (modified)
- `dr_saadat/apps/patients/api/views.py` (modified)
- `dr_saadat/apps/patients/tests/profiles.py` (added)
- `dr_saadat/apps/patients/tests/test_api.py` (modified)
- `dr_saadat/apps/patients/tests/test_file_number_migration.py` (modified)
- `dr_saadat/apps/treatments/api/views.py` (modified)
- `dr_saadat/apps/workforce/tests/test_api.py` (modified)
- `dr_saadat/config/urls.py` (modified)
- `dr_saadat/config/windows_backup_maintenance.py` (modified)
- `frontend/src/App.tsx` (modified)
- `frontend/src/api/auth.ts` (modified)
- `frontend/src/api/client.ts` (modified)
- `frontend/src/api/patients.ts` (modified)
- `frontend/src/api/preferences.ts` (added)
- `frontend/src/index.css` (modified)
- `frontend/src/pages/ApiPatientsPage.test.tsx` (modified)
- `frontend/src/pages/ApiPatientsPage.tsx` (modified)
- `frontend/src/pages/ApiSettingsPage.test.tsx` (modified)
- `frontend/src/pages/ApiSettingsPage.tsx` (modified)
- `frontend/src/pages/ApiStaffDirectoryPage.tsx` (modified)
- `frontend/src/pages/SettingsIdentityPanels.tsx` (modified)
- `frontend/src/pages/SettingsOperations.tsx` (added)
- `frontend/src/utils/authorization.ts` (modified)
- `tests/test_license_read_only.py` (modified)

## Additional review paths

- `dr_saadat/apps/core/api/exceptions.py` (modified)
- `dr_saadat/apps/identity/api/management_views.py` (modified)
- `dr_saadat/apps/identity/api/views.py` (modified)
- `dr_saadat/apps/identity/tests/test_settings_security.py` (modified)
- `frontend/src/App.tsx` (modified)
- `frontend/src/api/client.ts` (modified)
- `frontend/src/pages/ApiSettingsPage.test.tsx` (modified)
- `frontend/src/pages/ApiSettingsPage.tsx` (modified)
- `frontend/src/pages/SettingsDoctorSchedules.tsx` (added)
- `frontend/src/pages/SettingsOperations.tsx` (modified)

## Local verification gate

Preserve the interrupted worktree before switching to the verified remote revision. Use the same known local repository and fetch the branch directly from the actual GitHub URL; its local origin may be stale. Never run reset --hard or clean. Use a separate isolated PostgreSQL cluster/database for pytest, never the installed clinic database. Verify frontend typecheck, unit/component/page tests, lint, API-mode build, backend tests and migration checks. Only after passing these gates and reviewing the installer upgrade path should a new test installer be built; take a verified backup before any upgrade. The clinic operator must approve the actual settings pages before moving on to the next module.

## Local frontend verification — d93ef03

The operator supplied the complete PowerShell execution transcript for commit `d93ef03dfb7323275e70cea5dd9fa3015c187f83`. The original worktree changes were stashed and the checkout was clean at this exact revision before testing.

| Check | Result |
|---|---|
| TypeScript typecheck | Passed |
| Unit tests | 229 passed, 0 failed, 0 skipped |
| Component tests | 13 passed, 0 failed, 0 skipped |
| Page tests | 24 passed, 0 failed, 0 skipped |
| ESLint | 0 errors, 132 warnings |
| API-mode production build | Passed (1750 modules transformed) |

Total: 266 frontend tests passed. The two added weekly-schedule tests passed. Warnings are retained, not treated as a warning-free lint result. The transcript does not constitute a real Host/API, PostgreSQL, visual, or installed Windows acceptance test. Backend execution remains pending. The separate local Windows test runner below creates an isolated loopback PostgreSQL cluster; it never uses the installed clinic database or registers a service.

### Backend verification command

Run in ordinary (non-elevated) PowerShell from the reviewed checkout:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\test-backend-local-windows.ps1
```

The runner requires Python 3.14 and the project's installed development dependencies. It reads PostgreSQL executables from an existing runtime or the optional `-PostgresBin` directory, creates fresh temporary data and storage directories, uses random test-only credentials, checks migration consistency and runs the full pytest suite. It stops only the temporary instance on exit and restores process environment variables. Any failure or skipped test must be reviewed before building the installer.

## Local backend verification — 428b8ed1

Operator PowerShell transcript confirms the isolated Windows runner completed on source revision `428b8ed1f02681ad6307c75b3c7706c2e288dfa5`. Application source is unchanged from the frontend-tested revision d93ef03; 428b8ed1 added documentation and the test runner only.

- The first two attempts stopped before pytest: missing waitress, then access denied to the protected installed PostgreSQL executable directory. Resolved without modifying the installed runtime ACLs, using waitress 3.0.2 from the existing offline wheelhouse in a separate Python dependency directory and PostgreSQL 18.7 executables extracted into a user-owned temporary directory.
- Fresh isolated PostgreSQL cluster initialized, started on loopback with a separate port, and test-runner database created. Migration consistency: no changes detected.
- Full pytest: **686 passed, 2 skipped, 0 failed, 1 warning in 118.88 seconds**. Skips are non-Windows guard tests in tests/test_windows_service.py. The warning concerns the pytest cache directory, not application behavior.
- The isolated PostgreSQL process stopped successfully; temporary diagnostic files retained. No production service, database, license, or installed runtime permissions were modified by this run.
- Combined frontend and backend passed-test count: 952 (686 backend + 229 unit + 13 component + 24 page). This is automated test evidence, not visual or production acceptance.

Next gate: build a test-only Windows installer from the tested application revision, using the existing lab public license policy and offline prerequisites without replacing the installed license or live database. Review the build output and obtain an authenticated backup before any upgrade. No installer build, upgrade or visual inspection was performed as part of this test. Role-template acceptance, real multi-client settings/printing checks and production recovery remain outstanding.

## Local desktop security and test-installer build — 428b8ed1

Operator build transcript confirms the clean tracked source revision 428b8ed1, with the existing lab public license policy hash matching the previous lab bundle. Desktop npm ci succeeded; 11 Electron origin/security tests passed, zero failed or skipped. Combined successful automated test count is 963. Branding generation, fresh backend wheel, offline prerequisite verification (4 prerequisites and 24 Python wheels), API frontend rebuild, and x64 NSIS packaging succeeded.

- Installer: `artifacts/desktop/مدیریت مطب دکتر سعادت Setup 0.1.0.exe`, 579855388 bytes.
- Backend wheel SHA-256: `b9af4f3f82670023b532d962edc7e2f98754cdfc08c2e7170f223fe5725eaea3`.
- No code-signing certificate configured; installer is unsigned. npm emitted deprecated dependency warnings; this is not a dependency-security audit.
- Installer hash itself was not reported. Build success does not establish successful installed upgrade, live migration, visual behavior, role acceptance or multi-client behavior. Obtain and authenticate a new encrypted backup before upgrading; do not uninstall or reset the installed Host.
