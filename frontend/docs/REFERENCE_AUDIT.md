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
| `AppointmentsPage.tsx` | Legacy Jalali calendar and local appointment workflow | Demo mode only |
| `ApiAppointmentsPage.tsx` | Django-backed day list, server filters/pagination, create/edit/cancel/reschedule, appointment history and temporary-patient linking | Connected in API mode; broader calendar package/schedule rules/printing remain separate work |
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

## Destination API audit (main at 72d32d99d13e4ac48fbc2204955fc9b7332f96fb; 2026-12-05)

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
