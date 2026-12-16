# Design QA: payments, insurance, and accounting

Final result: passed for the implemented workflows (not pixel-identical to the mockups).

- Compared the three reference images with the rendered candidate at desktop size. Confirmed that the payment columns stack at 850 px, and that the default theme gives sufficient visible distinction to the payment action and the selected insurance tab.
- On the owner's Windows laptop, using synthetic data only: manager and receptionist created a case, recorded a treatment and cash payment, printed a test receipt, and retained the updated balance after reload. Both accounts opened their permitted insurance tabs. The manager opened the accounting summary and its four data-backed cards.
- The insurance view still selects referrals for one patient and one insurer. It does not claim to implement the mockup's clinic-wide worklist, dental image cells, or expiry-risk prediction. The accounting cards show available authoritative aggregates, not estimated profit or placeholder numbers.
- No active test installation or clinic records were modified by this candidate. No backend changes.

## Personnel shift screen

Final result: passed for the implemented shift workflow. A real synthetic roster row was created and rendered with doctor, hours, overtime, and attendance. The visual was captured at 1366 and 850 px. The limited receptionist fixture could neither open the shift tab nor query the shift endpoint. The original role boundaries and payroll workflow were kept; mockup-only date/status filters were not added.

## Installment plan and service tariff references

Final result: passed for the implemented workflows, not pixel-identical. An authorized manager created a synthetic plan in the new split form, checked the preview and paid all installments; the balance, short tracking serial and print data reconciled. The appointment shell and tariffs were left separate; tested tariff search, price history and adding one synthetic tariff through the editor. Tested saving in the default theme with visible contrast. The principal remains the amount of the exact eligible ledger obligation, not a manually entered amount. Catalog prices remain scoped to their versions, not fabricated as a universal value.

## Cobalt theme, submission history, and inventory movements

Final result: passed for the implemented workflows. The Cobalt setting was selected through the actual app, persisted after a reload and did not leak to the receptionist account; the original purple-accented Royal Navy setting could still be restored. Captured both palettes plus the new claims and inventory views on the Windows laptop using synthetic data. Checked expanding and collapsing a batch, reviewing and persisting a deduction, stock-in/stock-out and item, warehouse and type filtering. No screen presents fake batch identities, print options, unimplemented date filters or invented stock totals.

## Whole-program single-blue redraw

The earlier pass did not establish exact visual parity; technical tests were not a substitute for matching source composition. The revised pass first captured the installed version, then captured all 14 manager and eight receptionist main routes in the new candidate at 1366 and 1024 px. It keeps a single dark-blue shell and light workspace without changing stored account preferences. Main changes: responsive dashboard and patient layouts; calendar next to the daily queue at desktop widths; narrower treatment gutters; patient finance, dues and accounting hierarchy; more compact inventory, lab, insurance and staff toolbars; separated reporting criteria and results; separated document lookup and visual/print preview; one theme display in settings.
All 98 page tests, lint, type check and production build passed. Real synthetic browser workflows passed for opening a patient's installment from organization dues, paying a plan, receiving a lab order, showing a report and invoking the print preview. Verified the one applied theme despite another stored preference. This is a local review candidate, not pixel-identical and not deployed; screen references for reports, documents and some other subtabs were not available, and not every nested route/workflow was re-tested.
