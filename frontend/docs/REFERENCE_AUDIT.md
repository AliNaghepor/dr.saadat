# DR Frontend reference audit

## Source baseline inspected

- Repository: `DarkNightmare325/dr`
- Default branch: `main`, commit `1daeca35418e6ad9bb7860cee957e343f5121003` (2026-11-27).
- Newer reference branch: `drsaadatfast`, commit `9fa3623c7cc33cf3b6a4e50f41d9d073a40986d4` (2026-12-02 23:22 UTC), one commit ahead of `main` and not behind it. This branch is used for the latest visual/theme audit and current UI changes.
- `package.json` reports app version `1.0.17`, React 19.0.1, TypeScript 7.0.2, Vite 8.3.7, Tailwind 4, Vazirmatn Variable, lucide-react 0.546.0 and Electron 45. The destination frontend uses React/TS/Vite and the same visual/font/icon baseline, but does not pull in Electron or Tailwind without a concrete architecture need.
- `docs/PROJECT_STATUS.md` is older than the current package metadata (its last review says 2026-11-11 and version 1.0.10); do not treat it as the current release manifest.
- The main branch UI is an Electron-rendered React application. Its `ClinicContext` and Electron IPC/storage layer are tightly coupled to local data. Those implementation details are not copied into the API client.

## Page and component inventory

| Reference page/component | Responsibilities and behaviors observed | Destination treatment |
|---|---|---|
| `src/App.tsx` | Authentication/bootstrap gates, first-run setup, forced password change, storage recovery, theme migration, module routing and permission gates | Independent React app shell; server session is the authentication authority |
| `components/layout/WindowFrame.tsx` | Desktop window framing | Not copied; browser shell owns viewport |
| `components/layout/Header.tsx` | Clinic identity, notifications, navigation shortcuts, user actions and workday entry | Workday entry now opens the API-backed lifecycle modal in API mode; notifications remain unconnected |
| `components/layout/Sidebar.tsx` | Permission-aware module navigation and logout | Rebuild with responsive RTL navigation |
| `components/layout/BottomBar.tsx` | Bottom status/actions | Revisit with desktop packaging and device status requirements |
| `components/auth/LoginScreen.tsx` | Username/password, lock state and support unlock workflow | Session/CSRF login adapter; support unlock remains out of scope until API contract exists |
| `components/auth/FirstRunSetup.tsx` | Initial user creation | Backend bootstrap contract not present in the inspected route set |
| `components/auth/ClinicSetupWizard.tsx` | Clinic identity, staff, permissions, insurers and configurable base options | Split into settings/workforce/insurance flows; no invented setup endpoint |
| `components/auth/PasswordChangeScreen.tsx` | Forced password change and regular password update | Await explicit password endpoint |
| `components/auth/LicenseActivation.tsx` | Offline license activation | Desktop host/backend contract required; no renderer-only licensing |
| `components/auth/StorageRecovery.tsx` | Data integrity recovery and backup restoration | Server/local host lifecycle responsibility; not reproduced as fake UI |
| `components/dental/DentalChart.tsx` | FDI tooth selection, tooth states and print | Planned for treatment module using the actual tooth-chart API |
| `components/treatments/TariffSearchPicker.tsx` | Searchable tariff/service selector with listbox semantics | Reusable accessible selector to be implemented with tariff data contract |
| `components/treatments/ReferralCapBreakdown.tsx` | Insurance referral cap calculation and breakdown | Requires matching insurance/referral response schema |
| `components/workday/WorkDayModal.tsx` | Legacy mock open/close workday and locally calculated daily totals | Demo mode only; never used in API mode |
| `components/workday/ApiWorkdayModal.tsx` | Server-backed current status, immutable snapshot display, close and reason-required reopen | Connected to verified workday API; no client-side close-total calculation or pre-close preview |
| `components/InsuranceSubmissionPrintPreview.tsx` | Printable insurance submission | Rebuild after insurance claim and document contract stabilization |

### Main application pages

| Page | Behaviors/features identified | Current destination status |
|---|---|---|
| `DashboardPage.tsx` | KPI cards, selected-day calendar, today's appointments, quick actions, monthly financial summary, system status | Mock-only in demo mode; no invented dashboard endpoint in API mode |
| `PatientsPage.tsx` | Search/lookup, patient file, tabs for summary/appointments/treatments/payments/edit, referrals, medical history, print, archive/delete permissions | Initial list/search/create and summary detail; clinical tabs and full patient file remain |
| `AppointmentsPage.tsx` | Jalali calendar, doctor filter, day list, appointment create/edit/cancel/reschedule, patient lookup, print | Initial date list and create; calendar package, schedule rules, editing, cancellation, reschedule and print remain |
| `TreatmentsPage.tsx` | Patient lookup, FDI chart, tariff/service search, treatment entry/edit, discount reason and referral-cap confirmation | Planned; treatment endpoints and strict payloads reviewed |
| `PaymentsPage.tsx` | Patient account lookup, receipts, payment channels, installments, organization dues, tracking numbers, void/reversal flows | Planned; only available finance endpoints are mapped |
| `InsurancePage.tsx` | Insurers/contracts, tariff versions, claim batches, referrals, receipts, deductions and print | Planned; API route inventory reviewed |
| `AccountingPage.tsx` | Patient ledger, expenses, debtors, settlements, claims, installments, payroll/commission | Planned; finance API coverage is partial |
| `StaffPage.tsx` | Staff directory, users, roles/permissions, shifts, payroll, adjustments and payslip print | Planned; doctor CRUD and identity administration endpoints are distinct |
| `InventoryPage.tsx` | Stock catalog, low/depleted filters, stock in/out, transaction ledger and CSV export | No inventory API route found in destination; must not fabricate a contract |
| `ReportsPage.tsx` | Daily/doctor/debtor/claims/range/organization reports, print and export | No report aggregation route found in destination |
| `DocumentsPage.tsx` | Treatment sheet, insurance forms/lists, appointment card, patient lookup and print templates | Client-side print workflow planned; document data must come from real APIs |
| `SettingsPage.tsx` | Theme, clinic identity, configurable options, calendar, users/permissions, backups, audit and feature flags | Partial settings/audit APIs only; each capability requires explicit contract |

## Reference design language

The latest `drsaadatfast` branch adds `docs/UI_THEME_AUDIT_FA.md` and the `royal-navy` theme. Its current default palette is midnight navy (`#0B1424` app, `#08101E` sidebar, `#142239` primary surface, `#1B2C45` secondary surface), gold accent (`#E0C27F`, action `#80612C`), pale text (`#F2F5FA` / `#C1CCDA`), and semantic success/warning/danger/info colors. The reference Settings page supports eight themes; the latest static theme audit focuses on royal-navy, arctic-silver and graphite. The earlier UI handoff describes midnight-lavender and is superseded for the default visual direction. The destination uses royal-navy/gold, Vazirmatn Variable, FDI dental charting, Jalali dates, RTL navigation, clear action hierarchy and explicit status labels. It increases body text sizing, avoids tiny action targets, and keeps visible keyboard focus.

## Destination API audit (main at 279a361fcfc78bc8e5d6d310f5117ec496fe96f5; 2026-12-05)

| Domain | Registered routes verified | Notes |
|---|---|---|
| Identity | `/api/v1/auth/csrf/`, `login/`, `logout/`, `me/`, `permissions/` | Django session cookies; CSRF token returned in JSON |
| Patient | `GET/POST /api/v1/patients/`, `GET/PATCH /api/v1/patients/{uuid}/`, `medical/`, `options/`, history routes | Strict write serializer; one of national ID or alternate identifier; Jalali birth date accepted |
| Doctors | `GET/POST /api/v1/doctors/`, `GET/PATCH /api/v1/doctors/{uuid}/` | Separate doctor entity; not the same as all clinic staff |
| Appointments | List/create/detail/update/cancel/reschedule/history, patient link, doctor schedules and calendar routes | Create requires exactly one existing patient ID or temporary patient info; ISO date and time fields |
| Treatments | Sessions/items, tooth catalog/chart/status/history and notation preference | FDI chart and treatment session are distinct API resources |
| Finance | Payment channels, patient payments, cashbox summary/movements/adjustments, expenses/reversals | Does not imply full payroll or all legacy accounting features are already available |
| Insurance | Insurers/contracts, tariffs/categories/versions/mappings, services, referrals, claims batches/review, receipts | Several workflows have dedicated actions and must not be collapsed into generic CRUD |
| Workforce | Doctor directory | User and role administration are under identity admin routes |
| Organizations | List/create/detail | Patient organization reference is integer ID |
| Admin identity | Users, roles, permissions, user roles/status/password | Must be gated by server permissions |
| Audit | `/api/v1/admin/audit/events/` | Read-only event stream |
| Inventory/reports | No corresponding route registered in inspected main tree | Keep unconnected and document contract gap |
| Workdays | `GET /api/v1/workdays/current/`, `GET /api/v1/workdays/{YYYY-MM-DD}/`, `POST /api/v1/workdays/close/`, `POST /api/v1/workdays/reopen/` | Connected in API mode; raw permissions `workday.date.view`, `workday.close`, `workday.reopen`; close/reopen additionally require manager role or active superuser |

### Contract rules carried into the frontend

- API base defaults to same-origin. Destination backend intentionally does not enable CORS; Vite development proxies `/api` to `127.0.0.1:8000`. Production must serve the UI and API on one approved origin/reverse proxy.
- Auth uses Django server-side sessions. Bootstrap CSRF with `GET /api/v1/auth/csrf/`, then send `X-CSRFToken` for unsafe requests and retain the HttpOnly session cookie. Login rotates the CSRF token; the response token replaces the old token.
- Do not use localStorage for session IDs, credentials or authorization claims.
- Handled errors use `{ error: { code, message, details } }`; branch on stable `error.code`, not message text.
- Paginated collections use `count`, `next`, `previous`, `results`; page size defaults to 20 and is capped at 50.
- Strict serializers reject unknown/read-only fields. Send only fields verified in the relevant request serializer.
- UI permission filtering is convenience only. Backend authorization is authoritative.
- Until a domain UI/API pair is complete, the page must be clearly marked incomplete and must not imply that mock data was persisted.

## Initial destination implementation

The first frontend increment creates the independent `frontend/` Vite application, app shell, login, RTL styles, API client, mock-mode dashboard, patient list/search/create and appointment list/create. The remaining modules are intentionally shown as mapped/not-yet-operational rather than pretending to be complete.

## Design and accessibility references

- W3C WCAG 2.2: https://www.w3.org/TR/WCAG22/ — text contrast, resize, keyboard focus and target interaction.
- GOV.UK error message: https://design-system.service.gov.uk/components/error-message/ — explain the problem and how to fix it; preserve entered values.
- GOV.UK error summary: https://design-system.service.gov.uk/components/error-summary/ — provide a linked summary and move focus to it after submit errors.
- UK Parliament form design: https://designsystem.parliament.uk/how-tos/designing-forms — single-column form groups and labels independent from placeholders.
- MDN CSS logical properties: https://developer.mozilla.org/en-US/docs/Web/CSS/Guides/Logical_properties_and_values — direction-relative spacing and positioning for RTL/LTR.
- MDN direction: https://developer.mozilla.org/en-US/docs/Web/HTML/Global_attributes/dir — use the document `dir` attribute for writing direction.


## Current destination runtime baseline — 2026-12-05

- **Destination repository:** `AliNaghepor/dr.saadat`
- **Inspected branch / revision:** `main` at `72d32d99d13e4ac48fbc2204955fc9b7332f96fb` (PR #80, workday API lifecycle integration).
- **Reference repository:** `DarkNightmare325/dr`; the earlier reference audit above remains the source for product behavior and visual language. Reference Electron/IPC persistence is not copied into the browser API runtime.
- **Scope:** static, read-only inspection of the current destination tree, entry point, module routing, page wrappers, API adapters, ClinicContext storage guards, package scripts and README. No local test was run as part of this source inspection.

### Runtime route and data-source matrix

The table describes what the application actually renders when `VITE_DATA_MODE=api`; an adapter existing in the tree is not counted as an integrated workflow by itself.

| Module / route | API-mode render target | Observed data source | Current operational boundary |
|---|---|---|---|
| Authentication | `ClinicContext` + `LoginScreen` | Django session bootstrap/login/logout via `api/auth.ts` and CSRF-aware `api/client.ts` | Session boundary is API-backed; password-change and first-run/setup flows still need their own verified backend contracts. |
| Patients | `ApiPatientsPage` | `patientsApi`; embedded dental chart, treatment session and patient-payment panels call domain adapters | Partial: directory/search, demographic detail/create/update and selected clinical/financial panels exist; full medical history, document and patient-account coverage is not established. |
| Appointments | `AppointmentsPage` wrapper selects `ApiAppointmentsPage` | `appointmentsApi`, `doctorsApi`, `patientsApi` | API-backed list/create/update/cancel/reschedule flows exist; calendar, schedule, timezone, waitlist and edge-case acceptance still require task-level verification. |
| Payments | `ApiFinanceOperationsPage` (receipts section) | `financeOperationsApi`, `financeApi` | Partial: patient receipts and payment-channel workflow; not a complete patient ledger/installment/payroll implementation. |
| Accounting | `ApiFinanceOperationsPage` (cashbox and expenses sections) | `financeOperationsApi` | Partial: cashbox summary/movements/adjustments and expenses/reversal; not the complete accounting domain. |
| Insurance | `ApiInsuranceClaimsPage` | `insuranceApi`, `insuranceClaimsApi`, `patientsApi` | Partial claims/referrals/receipts workflow; contract administration, full reconciliation and every legacy insurance flow are not yet proven complete. |
| Staff | `StaffPage` wrapper selects `ApiStaffDirectoryPage` | `staffApi` and doctor APIs where used | Directory only; user/role administration, shifts, attendance, payroll and commissions are separate unfinished workflows. |
| Reports | `ReportsPage` wrapper selects `ApiPaymentBreakdownReport` | Finance reporting adapter | Only the payment breakdown report is API-backed; no complete dashboard or clinic-wide report aggregation is established. |
| Workday | `ApiWorkdayModal` in API mode | `workdaysApi` | Server-authoritative current/day lookup, close and reason-required reopen; totals are snapshots from the server, not calculated in the browser. |
| Dashboard | `DashboardPage` | `ClinicContext` state; no dashboard API adapter imported | Not a live API dashboard. Treat its aggregates as unavailable/unverified in API mode; do not describe them as server data. |
| Treatments module | `TreatmentsPage` | Legacy `ClinicContext` commands/state; no API adapter in this page | Not API-integrated. The patient page's embedded treatment-session panel does not make the full Treatments module operational. |
| Inventory | `InventoryPage` | Legacy `ClinicContext` state/commands | No verified inventory API route or API page; not operational in API mode. |
| Documents | `DocumentsPage` | Local UI/print workflow and `ClinicContext` | No verified document API workflow; do not imply server persistence or secure document storage. |
| Settings | `SettingsPage` | Legacy `ClinicContext` state/commands | Not API-integrated as a complete clinic settings workflow. |
| Legacy patients / appointments / staff / payments / accounting / insurance / reports | Demo-mode wrappers or pages only | Local Context and demo data in mock mode | Must not be presented as production-backed data. |

### API adapter inventory (presence, not completion)

Current adapters under `frontend/src/api/` include `auth.ts`, `client.ts`, `config.ts`, `patients.ts`, `appointments.ts`, `doctors.ts`, `staff.ts`, `treatments.ts`, `finance.ts`, `insurance.ts` and `workdays.ts`. The adapter inventory must be reconciled with the actual page route and request-state handling before a domain is accepted.

### Mock, local-state and persistence boundary

- `frontend/src/api/config.ts` selects `api` only when `VITE_DATA_MODE=api`; otherwise it defaults to `mock`. `frontend/README.md` documents the mock mode as synthetic demonstration data and API mode as the Django-backed mode.
- In API mode, `loadFromStorage()` returns its fallback before reading browser `localStorage` or Electron storage, and `saveManyToStorage()` returns before writing. This prevents ClinicContext's legacy clinic collections from becoming a hidden API-mode persistence layer.
- This guard does **not** make every page API-backed. Any API-mode route still rendering a legacy Context-driven page (notably Treatments, Dashboard, Inventory, Documents and Settings) must be treated as incomplete/unverified, not as persisted server functionality.
- `AppointmentsPage`, `StaffPage` and `ReportsPage` are wrappers that select API-specific children in API mode; their mock implementations remain separate.
- Production deployment must explicitly set `VITE_DATA_MODE=api`. The current default is mock mode, so deployment configuration must be checked rather than inferred from a successful build.
- The API client uses same-origin requests, `credentials: include`, CSRF bootstrap and `X-CSRFToken` for unsafe methods. Do not store credentials, session IDs or authorization claims in browser storage.

### Baseline findings and follow-up

1. **Critical:** API-mode route parity is incomplete. Treatments, Dashboard, Inventory, Documents and Settings still render legacy/context-driven pages without a corresponding complete API workflow.
2. **Critical:** the default data mode is `mock`; deployment must explicitly select API mode and verify the resulting built artifact/configuration.
3. **High:** current patient and finance/insurance integrations are partial slices, not end-to-end domain completion.
4. **High:** Staff API mode currently exposes a directory surface only; identity, role, shift, attendance and payroll flows must be tracked separately.
5. **High:** browser/E2E coverage remains a separate outstanding baseline item (DR-00-12); current package scripts cover unit, component and page tests but do not define a browser E2E command.
6. No Backend file, API contract, migration, shared CI workflow or main-branch file is changed by this audit.

### Reproducible local baseline commands

Run in PowerShell from the repository root after checking out this audit branch:

```powershell
Set-Location .\frontend

node --version
npm --version

npm ci
npm run lint
npm run typecheck
npm run test
npm run test:components
npm run test:pages
npm run test:coverage
npm run build
npm audit --audit-level=high
```

Expected toolchain from `frontend/README.md`: Node.js `22.23.5`, npm `10.9.9`. Record each command's exit code and full summary. A successful build or test suite does not change any workflow above to operational without its domain acceptance criteria and API/permission evidence.
