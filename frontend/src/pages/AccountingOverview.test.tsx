import test from 'node:test';
import { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, render, screen } from '@testing-library/react';

const calls: string[] = [];
const report = { patient_receipts: { total_amount_rial: 500, cash_amount_rial: 200, card_amount_rial: 300, bank_transfer_amount_rial: 0 }, insurance_receipts: { amount_rial: 400 } };
mock.module('../api/finance', { namedExports: {
  financeReportsApi: { paymentBreakdown: async (q?: object) => { calls.push(q ? 'today' : 'all'); return report; } },
  financeOperationsApi: { cashboxSummary: async () => { calls.push('cash'); return { balance_rial: 80, cash_in_rial: 100, cash_out_rial: 20 }; }, listPatientPayments: async () => { calls.push('recent'); return { results: [] }; } },
} });
mock.module('./PatientPrint', { namedExports: { PatientPrint: () => null } });
const { AccountingOverview } = await import('./AccountingOverview');
afterEach(() => { cleanup(); calls.length = 0; });

test('authorized accounting loads actual all-time and daily summaries plus recent receipts', async () => {
  render(<AccountingOverview canReports canCashbox canRecent canPrint={false}/>);
  await screen.findByText('فیشی برای نمایش وجود ندارد.');
  assert.deepEqual(calls, ['all','today','cash','recent']);
  assert.ok(screen.getByText('مجموع دریافتی ثبت‌شده مطب'));
});
test('cash-only grant does not query or expose reports and receipts', async () => {
  render(<AccountingOverview canReports={false} canCashbox canRecent={false} canPrint={false}/>);
  await screen.findByText('صندوق');
  assert.deepEqual(calls, ['cash']);
  assert.equal(screen.queryByText('آخرین فیش‌های دریافتی'), null);
});