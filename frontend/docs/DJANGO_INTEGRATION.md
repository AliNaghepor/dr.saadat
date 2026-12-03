# Django API integration

## Runtime modes

- `VITE_DATA_MODE=mock` is the current default. The copied reference UI continues to run with its existing local demo data.
- `VITE_DATA_MODE=api` selects the Django-backed runtime. The session bootstrap and login/logout flow are now connected; domain screens must still be migrated individually before this mode is suitable for daily clinic work.

The API client uses same-origin requests, HttpOnly Django session cookies, and the CSRF token returned by `GET /api/v1/auth/csrf/`. It does not store session identifiers or authorization claims in browser storage. In development, Vite proxies `/api` to `VITE_API_PROXY_TARGET` (default `http://127.0.0.1:8000`).

## Verified API adapters

The following paths and request/response fields were checked against the destination backend's URL configuration, views, and serializers on `main`:

| Adapter | Endpoints | Status |
|---|---|---|
| `auth.ts` | `/api/v1/auth/csrf/`, `login/`, `logout/`, `me/` | Connected to App/ClinicContext; HttpOnly session cookie + in-memory CSRF token |
| `patients.ts` | `/api/v1/patients/`, `{uuid}/` | Directory list, server-side search and pagination plus demographic create/update are connected in `ApiPatientsPage`; medical, insurance and financial chart sections remain deferred |
| `appointments.ts` | `/api/v1/appointments/`, `{uuid}/`, `{uuid}/cancel/`, `{uuid}/reschedule/` | Typed list, detail, create, update, cancel and reschedule adapter; strict patient-source union for create |
| `doctors.ts` | `/api/v1/doctors/`, `{uuid}/` | Typed list, detail, create and update adapter; API-mode workspace supports doctor list/create/update with `doctors.read` and `workforce.manage` respectively |
| `treatments.ts` | `/api/v1/treatments/teeth/`, `preferences/dental-notation/`, `patients/{uuid}/tooth-chart/`, `patients/{uuid}/teeth/{fdi}/status/`, `sessions/`, `sessions/{uuid}/`, `sessions/{uuid}/history/`, `sessions/{uuid}/items/`, `items/{uuid}/` | Patient dental chart read/update/history plus patient treatment-session list/create/detail/update/history and treatment-item manual/tariff create, read and status update; sessions require `treatments.read` + `patients.read`, create requires `treatments.create`, update requires `treatments.update`, completion requires `treatments.approve`, and history requires `treatments.history.read`; all session operations also require `patients.read`. Manual treatment-item creation is connected for users with `treatments.create` plus `doctors.read` or `workforce.manage`; tariff-based creation additionally requires `insurance.tariffs.read` and `insurance.tariff_versions.read`; referral-backed treatment creation is connected through patient referral selection; insurance-only treatment and referral submission/claims remain deferred |
| `finance.ts` | `/api/v1/finance/payment-channels/?active_only=true`, `/api/v1/finance/patient-payments/`, `/api/v1/finance/reports/payment-breakdown/` | Patient payment capture from the patient directory; active card/bank channel lookup; read-only payment breakdown report. Recording requires `finance.patient_payment.record`; card/bank channel lookup requires `finance.payment_channel.view`; report requires `finance.reports`. Amounts are whole Rial and the server creates the ledger receipt/cashbox movement |
| `insurance.ts` | `/api/v1/insurance/tariffs/`, `/api/v1/insurance/tariffs/{uuid}/version/?on=YYYY-MM-DD`, `/api/v1/insurance/referrals/?patient_id={uuid}`, `/api/v1/insurance/insurers/{uuid}/tariff-versions/?is_active=true` | Active clinic tariff search, server-resolved price version by treatment date, patient referral lookup, and insurer-specific active tariff items; requires `insurance.tariffs.read`, `insurance.tariff_versions.read`, or `insurance.referrals.read` respectively (referral lookup also requires `patients.read`) |
| `staff.ts` | `/api/v1/staff/`, `{uuid}/` | Typed list, detail, create and update adapter; API-mode workspace supports server search, status filtering, pagination and permission-gated create/update; delete is not exposed |

## Authentication and authorization bridge

- API-mode session bootstrap checks `/api/v1/auth/me/`; login obtains CSRF first and posts credentials; logout invalidates the server session.
- API mode bypasses the legacy browser/Electron clinic-data storage helpers. It does not read or write clinic records through `localStorage`.
- Django roles `manager` and `software_support` are deliberately represented by a neutral frontend role so legacy role shortcuts cannot grant broad client access.
- `patients.read` maps to patient-directory navigation, list, and search presentation. It does not grant the frontend's `open_patient_record` capability: the current patient read serializer exposes demographics only, not the full clinical, financial, and insurance record required by the legacy patient detail screen. Unknown backend permissions are ignored. Patient demographic create requires `patients.create`; demographic update requires both `patients.update` and `patients.read`. Primary-doctor assignment is intentionally not exposed in this form because it has a separate grant.
- `appointments.read` maps to appointment-page entry and list access. The API appointments screen checks raw `appointments.create`, `appointments.update`, `appointments.cancel`, and `appointments.reschedule` grants independently before showing each action. Existing-patient booking additionally requires `patients.read`; temporary-patient booking does not. Doctor selection requires `doctors.read` or `workforce.manage`. Appointment updates respect the backend's closed-state and forward-only status transitions. `staff.directory.view` maps to staff-page entry and operational-staff read access; `staff.directory.manage` additionally exposes staff create/update controls. `doctors.read` maps to workspace entry and doctor-profile read access; `workforce.manage` additionally exposes doctor create/update controls. The raw Django grant codes are retained for these API-specific section and action checks; doctor-profile permissions are not conflated with operational staff-directory permissions. Neither workforce resource exposes delete actions.
- The backend remains the authorization authority. The frontend permission bridge controls presentation only and does not replace Django permission checks.

## Patient directory integration boundary

- In API mode, the patient directory list, quick filter, and search use Django's paginated `GET /api/v1/patients/` endpoint. Loading, empty, and request-error states are shown without falling back to local demo data.
- The current patient read serializer does not provide the legacy screen's full clinical, insurance, and financial record. The API-mode patient workspace limits demographic editing to patient identity fields. Dental chart data is surfaced through the separate permission-gated `ApiDentalChartPanel`; its FDI identifiers remain canonical even when Palmer notation is selected. Treatment sessions are listed and created per patient; session notes/status can be updated with `treatments.update`, completion additionally requires `treatments.approve`, and audit history requires `treatments.history.read`. Treatment items are displayed from the server response and their status transitions can be updated with `treatments.update` (completion additionally requires `treatments.approve`). Patient receipt capture is available from the directory with `finance.patient_payment.record`; cash-only capture does not require channel lookup, while card and transfer require `finance.payment_channel.view` and the matching active destination. Manual items can be created with an active doctor selected from Django. Tariff-based items can also be created when the user has `insurance.tariffs.read` and `insurance.tariff_versions.read`; the UI resolves the price for the session date and the backend resolves it again when saving. Referral-backed item creation is connected for unsent patient referrals: the UI sends the referral ID and optional cap-overflow confirmation, while the backend calculates insurance/patient shares and validates insurer, referral, expiry, contract and cap. Manual referral-backed prices must be whole Rial values. Optional insurer alternative tariff-item selection is connected for referral-backed clinic-tariff items; the backend validates that the selected item belongs to the referral insurer and calculates the resulting shares. Insurance-only treatment, referral submission/claims and editing financial/doctor fields remain deferred. Medical history remains a separate endpoint and permission boundary and is not yet surfaced in the UI.
- The directory mapper deliberately does not copy `national_id` into the legacy frontend patient model. However, the current backend serializer still includes `national_id` in the HTTP response, so the value remains visible in browser Network tools. This is a backend response-data exposure to address in a separate, explicitly approved backend change; masking it in the UI is not a security control.
- The directory API does not provide last-visit date or account balance; those values are not fabricated or displayed as real data.

The source application's `ClinicContext` still owns the legacy domain model. Patient demographic create/update are wired to Django; medical-history and other domain mutations are not yet wired. Keep API mode limited to integration testing until each domain is migrated end-to-end (loading, writes, loading/error states, and server permission failures). Never silently fall back from a failed API request to local mock data in API mode.

## Not yet represented by a backend contract

Inventory and workday operations, plus some desktop-only workflows, do not have matching registered API endpoints in the audited backend. The read-only finance payment-breakdown report is surfaced in the Reports module in API mode. Other financial workflows remain preview-only until their complete contracts and permissions are integrated. Screens without a connected, verified workflow remain mock/demo-only; do not invent URLs for them.

## Current rollout status (2026-12-04)

The browser application is in a staged integration state, not yet a production-ready clinic system.

| Area | Current source | Persistence / boundary |
|---|---|---|
| Login, session bootstrap, logout | Django API | Server session cookie + in-memory CSRF token |
| Patient directory and search | Django API | Server pagination; no fallback to demo records on API failure |
| Patient demographics list/create/update | Django API | Server-side pagination and demographic writes; no national ID is displayed in the directory UI |
| Dental tooth chart | Django API read/update/history | Separate permission-gated panel; status updates and history use dedicated endpoints |
| Treatment sessions and items | Django API list/create/update/history; manual/tariff item create, item status update, referral selection and insurer alternative tariff item | Per-patient sessions; session/item state transitions follow backend rules; price and insurance/patient shares are server-calculated; insurance-only treatment and financial/doctor-field editing remain deferred |
| Patient payment capture | Django API payment-channel lookup and patient-payment create | Permission-gated receipt form supports cash, card and transfer; card/transfer require active channel and tracking/reference; server ledger and cashbox records are returned; no patient balance or payment history is shown |
| Patient medical history, insurance and financial chart | Not connected end-to-end | Do not treat directory data as a complete patient chart |
| Appointments | Django API list/create/update/cancel/reschedule | Date-filtered server pagination; create supports exactly one existing or temporary patient source; update is limited to reason/status/follow-up; cancellation and rescheduling use dedicated endpoints |
| Operational staff directory | Django API list/create/update | Server search, status filtering and pagination; create/update only with `staff.directory.manage`; no delete |
| Doctors | Django API list/create/update in a separate section of the staff workspace | Server search and pagination; create/update only with `workforce.manage`; no delete |
| Remaining finance operations, payment history/reconciliation, insurance claims and receipt allocation, accounting, shifts, payroll, user administration, inventory and workday | Partial backend endpoints exist in several domains; no complete frontend workflow yet | Not connected end-to-end; do not treat preview UI changes as persisted to Django. Patient receipt capture and the read-only payment-breakdown report are separate connected workflows |
| Documents and desktop-only workflows | Partially local / desktop-specific | Preview or deferred |

The application now displays a persistent mode notice while authenticated:
- In API mode it identifies the connected areas and warns that all other modules are preview-only and are not saved to Django.
- In Mock mode it identifies the entire environment as demo data.

Do not enter real clinical or financial information into modules that are not connected end-to-end. A successful login or patient-directory request does not mean the rest of the clinic system is backed by Django.

## Local API-mode smoke test

1. Start the Django development server on `http://127.0.0.1:8000`.
2. In `frontend/.env.local`, set:
   `VITE_DATA_MODE=api`
   `VITE_API_PROXY_TARGET=http://127.0.0.1:8000`
3. Restart the Vite dev server after changing environment variables.
4. Sign in with a local Django account. Do not send credentials in chat.
5. Verify the patient directory loads, server-side search works, and page navigation requests the next server page. With `patients.create`, create a test patient using either a valid national ID or an alternate identifier; with `patients.update` plus `patients.read`, edit demographic fields and confirm the server response is reflected.
6. With `treatments.tooth_chart.read`, verify the patient dental chart loads from Django. With `treatments.tooth_chart.manage`, update a test tooth status and confirm the server result; with `treatments.history.read`, verify the audit history is displayed. Verify missing grants hide the corresponding actions.
7. With `finance.patient_payment.record`, record a cash-only receipt for a test patient and verify the returned ledger entry and amount. With `finance.payment_channel.view`, verify active card terminals and bank accounts are loaded, and that card/transfer amounts require the matching channel and tracking/reference values. Confirm the UI does not claim to show the patient's outstanding balance.
8. With `treatments.read`, open a patient's treatment sessions. With `treatments.create`, create a test session; with `treatments.update`, edit its note and perform an allowed status transition. Verify that completion is unavailable without `treatments.approve`, and that session history is only available with `treatments.history.read`. With `treatments.create` and `doctors.read` (or `workforce.manage`), add a manual treatment item using an active doctor; verify the server-calculated patient share and displayed Rial values. With `insurance.tariffs.read` and `insurance.tariff_versions.read`, add a tariff-based item and verify the displayed version is valid on the session date and the saved price comes from the server. With `insurance.referrals.read`, select an unsent referral for the patient and verify the returned insurance and patient shares are calculated by Django; when `insurance.tariff_versions.read` is available, optionally select an insurer tariff item and verify the server-calculated shares; use the explicit cap-overflow confirmation only when appropriate. Verify item status transitions follow the backend state machine; completing an item is unavailable without `treatments.approve`. Insurance-only items and referral submission/claims remain deferred.
11. Verify that a failed API request displays an error instead of demo patient rows.
12. Open the appointment page and verify the date-filtered list and server pagination.
13. With `appointments.create`, `doctors.read` (or `workforce.manage`), and optionally `patients.read`, verify temporary-patient and existing-patient booking respectively. Confirm the UI never submits both patient sources.
14. Verify `appointments.update` exposes only reason/status/follow-up changes and that closed appointments allow follow-up-only updates.
15. Verify `appointments.cancel` and `appointments.reschedule` appear only with their respective grants; confirm scheduling conflicts and invalid state transitions are shown as server errors.
16. Verify staff and doctor create/update controls remain separately gated by `staff.directory.manage` and `workforce.manage`.
17. Confirm that the mode notice remains visible on every authenticated module.

This smoke test does not certify patient payment history/reconciliation, the complete treatment/insurance workflow (including insurance-only treatment, referral submission and claims), patient clinical-record mutations, accounting, inventory, payroll, or other reporting workflows beyond the payment-breakdown summary. Appointment scheduling still depends on the backend's doctor schedule and conflict rules; a visible form does not guarantee a requested slot is available.