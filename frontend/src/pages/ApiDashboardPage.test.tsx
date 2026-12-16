import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';

let grants: string[] = [];
let role = 'tech_admin';
const clinicCalls: Array<{ date_from: string; date_to: string; sections: string[] }> = [];
const periodCalls: Array<{ date_from: string; date_to: string }> = [];
const payments = {
  patient_receipts: { total_amount_rial: 1000, cash_amount_rial: 1000, card_amount_rial: 0, bank_transfer_amount_rial: 0 },
  insurance_receipts: { amount_rial: 2000 }, discounts: { total_amount_rial: 0 },
};
mock.module('../context/ClinicContext', { namedExports: { useClinic: () => ({ currentUser: { role, apiPermissionCodes: grants } }) } });
mock.module('../api/finance', { namedExports: { financeReportsApi: {
  clinic: async (input: typeof clinicCalls[number]) => {
    clinicCalls.push(input);
    return { date_from: input.date_from, date_to: input.date_to, sections: { patients: { created_count: 7 }, finance: { payment_breakdown: payments } } };
  },
  paymentBreakdown: async (input: typeof periodCalls[number]) => {
    periodCalls.push(input);
    return payments;
  },
} } });
const { ApiDashboardPage } = await import('./ApiDashboardPage');
afterEach(() => { cleanup(); grants = []; role = 'tech_admin'; clinicCalls.length = 0; periodCalls.length = 0; });

test('dashboard never requests reports for a reception account or missing report grant', () => {
  render(<ApiDashboardPage/>);
  assert.ok(screen.getByRole('alert'));
  assert.equal(clinicCalls.length, 0);
  cleanup();
  role = 'receptionist'; grants = ['finance.reports', 'patients.read'];
  render(<ApiDashboardPage/>);
  assert.ok(screen.getByRole('alert'));
  assert.equal(clinicCalls.length, 0);
});

test('dashboard requests only permitted sections and four non-overlapping monthly periods', async () => {
  grants = ['finance.reports', 'patients.read'];
  render(<ApiDashboardPage/>);
  await screen.findByText('دریافتی در چهار بازه ماه');
  assert.deepEqual(clinicCalls[0].sections, ['patients', 'finance']);
  assert.equal(periodCalls.length, 4);
  assert.equal(periodCalls[0].date_from, clinicCalls[0].date_from);
  assert.equal(periodCalls[3].date_to, clinicCalls[0].date_to);
  for (let index = 1; index < 4; index++) {
    assert.equal(Date.parse(periodCalls[index].date_from) - Date.parse(periodCalls[index - 1].date_to), 86400000);
  }
  assert.ok(screen.getByText('پرونده‌های جدید'));
  assert.equal(screen.queryByText('نوبت‌ها'), null);
  fireEvent.change(screen.getByLabelText('بازه'), { target: { value: 'year' } });
  await waitFor(() => assert.equal(clinicCalls.length, 2));
  await screen.findByText('پرونده‌های جدید');
  assert.equal(periodCalls.length, 4);
  assert.equal(screen.queryByText('دریافتی در چهار بازه ماه'), null);
  assert.ok(Date.parse(clinicCalls[1].date_to) - Date.parse(clinicCalls[1].date_from) >= 364 * 86400000);
});
