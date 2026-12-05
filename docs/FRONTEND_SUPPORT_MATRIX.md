# Frontend browser and device support matrix

- **Status:** Provisional target and validation plan; no new browser compatibility claim is made by this document.
- **Reviewed revision:** `d4a88166c4dd1d7f5c437f33589c93d5e1b06b02`
- **Primary development environment:** Windows 11 x64
- **macOS:** Explicitly deferred until the final cross-platform validation phase.

## 1. Operating-system matrix

| Platform | Intended role | Evidence currently available | Status |
|---|---|---|---|
| Windows 11 x64 | Primary developer and target environment | Frontend dependency install, lint, typecheck, unit/component/page tests, coverage, audit and build passed locally on the preceding tested branch head | Build/test validated; browser runtime matrix still pending |
| Linux (Debian 12 container) | Reproducible CI/build environment | Full frontend check set passed in Docker using Node 22.23.5 and npm 10.9.9 | Build/test validated; this does not prove desktop-browser compatibility |
| macOS | Future developer/browser platform | No validation in this delivery phase | Deferred; do not claim support yet |
| iOS / Android | Not a committed native-client target | No device/browser validation recorded | Not in the current support commitment |

## 2. Browser matrix

The following are candidate targets for the browser validation phase. A target becomes **supported** only after the listed smoke and critical-flow checks pass on the exact browser/OS combination.

| Browser | Candidate target | Current evidence | Status |
|---|---|---|---|
| Google Chrome — latest stable | Primary Chromium browser on Windows 11 | No browser E2E run recorded | Target; unverified |
| Microsoft Edge — latest stable | Secondary Chromium browser on Windows 11 | No browser E2E run recorded | Target; unverified |
| Mozilla Firefox — latest stable | Independent browser engine on Windows 11 | No browser E2E run recorded | Target; unverified |
| Safari — current supported macOS release | Deferred with macOS | No validation recorded | Deferred |
| Mobile Chrome / Safari | Responsive inspection only after desktop baseline | No device validation recorded | Not committed |

Do not infer Safari support from Chromium or Linux CI success. Do not infer browser support from a successful Vite production build.

## 3. Viewport and zoom matrix

| Dimension | Required test values | Expected validation |
|---|---|---|
| Narrow mobile viewport | 360 CSS px | No horizontal page overflow; essential actions and navigation remain reachable |
| Tablet portrait | 768 CSS px | Navigation and dense tables remain usable; dialogs fit viewport |
| Compact desktop | 1024 CSS px | Main workflows remain usable without clipped actions |
| Standard desktop | 1280 CSS px | Primary target layout and RTL navigation |
| Wide desktop | 1440 CSS px | Content remains readable; no excessive line length or stretched controls |
| Browser zoom | 100%, 200%, 400% | Content and controls remain available; 400% reflow must be assessed at an equivalent 320 CSS px viewport where applicable |

A passing result must be recorded per page/workflow, not inferred from a single screenshot of the dashboard.

## 4. Input, direction and accessibility matrix

- Keyboard-only navigation: every interactive control is reachable in a logical order; focus is visible and not obscured.
- Pointer and touch: controls should preferably provide a 44×44 CSS px interaction area; WCAG 2.2 target-size exceptions must be reviewed rather than assumed.
- RTL/LTR: Persian content uses RTL layout; phone numbers, identifiers, dates, currency and technical values use intentional direction isolation.
- Text: Persian and Latin fallback fonts, Persian/Latin digits, copy/paste and long unbroken identifiers are checked.
- Tables and dialogs: horizontal overflow is contained; modal focus, escape/close behavior and focus restoration are verified.
- Screen readers: labels, headings, status messages, validation errors and loading states expose meaningful accessible names/roles.
- Color and motion: contrast, non-color status cues, reduced-motion behavior and focus indicators are reviewed.

## 5. Evidence and release policy

For every validated combination, record:

1. Exact OS build, browser name/version and viewport.
2. Page/workflow and data mode (API or explicitly labelled Demo).
3. Zoom level, keyboard/touch input method and relevant accessibility checks.
4. Pass/fail result, reproducible defect and screenshot/video only with synthetic data.
5. Exact commit SHA tested.

Until evidence is recorded, status remains **target / unverified**. The Linux Docker test suite validates the toolchain and build pipeline; it is not browser compatibility evidence. macOS testing remains deferred by project decision and must be completed before making a cross-platform support claim.
