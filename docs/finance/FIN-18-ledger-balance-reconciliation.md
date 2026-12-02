# FIN-18 — Reconcile patient ledger and balance projection

The immutable patient ledger is authoritative. PatientAccount.balance_rial is a rebuildable projection and must equal the sum of balance_delta_rial for that account.

This regression covers obligations, receipts, discounts, credits, and refunds. It also proves that ledger allocations and zero-value receipts do not create a second balance movement. Finally, it deliberately corrupts the cached projection and verifies that the rebuild service restores the exact ledger-derived value.

The report-side reconciliation remains coupled to FIN-16, because the finance reporting read model has not yet been implemented. FIN-18 must not be marked fully complete until those report totals are also reconciled against the ledger.
