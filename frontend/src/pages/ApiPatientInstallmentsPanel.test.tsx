import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';

const schedules = [{
  id: 'revision-a', plan_id: 'plan-a', revision_number: 1, installment_count: 2,
  installments: [
    { id: 'row-a', sequence: 1, due_date: '2027-01-01', amount_rial: 3000, paid_amount_rial: 1000, remaining_amount_rial: 2000, status: 'partial', is_overdue: true },
    { id: 'row-b', sequence: 2, due_date: '2027-02-01', amount_rial: 3000, paid_amount_rial: 0, remaining_amount_rial: 3000, status: 'unpaid', is_overdue: false },
  ],
}];
const createCalls: Array<{ patientId: string; input: Record<string, unknown> }> = [];
const payCalls: Array<{ patientId: string; planId: string; input: Record<string, unknown> }> = [];
let eligibleCalls = 0;
mock.module('../api/finance', {
  exports: {
    financeApi: {
      listPaymentChannels: async () => ({ results: [] }),
      recordPatientPayment: async () => { throw new Error('Installment must use scoped payment API'); },
    },
    patientFinanceApi: {
      listInstallments: async () => ({ results: schedules, count: 1, next: null, previous: null }),
      listEligibleObligations: async () => {
        eligibleCalls++;
        return { results: [{ id: 'obligation-a', amount_rial: 6000, created_at: '2026-12-01T10:00:00Z' }], count: 1, next: null, previous: null };
      },
      createInstallments: async (patientId: string, input: Record<string, unknown>) => {
        createCalls.push({ patientId, input });
        return { plan_id: 'plan-new' };
      },
      payInstallment: async (patientId: string, planId: string, input: Record<string, unknown>) => {
        payCalls.push({ patientId, planId, input });
        return { ledger_entry_id: 'ledger-1', amount_rial: input.cash_amount_rial, mapping_ids: ['mapping-1'] };
      },
    },
  },
});
mock.module('./PatientPrint', { exports: { PatientPrint: () => null } });
const { ApiPatientInstallmentsPanel } = await import('./ApiPatientInstallmentsPanel');
afterEach(() => {
  cleanup();
  createCalls.length = 0;
  payCalls.length = 0;
  eligibleCalls = 0;
});
const read = 'finance.view_installment_plan';
const create = 'finance.create_installment_plan';
const pay = ['finance.allocate_installment_payment', 'finance.patient_payment.record'];

test('read permission alone shows overdue schedule but no write controls', async () => {
  render(<ApiPatientInstallmentsPanel patientId="patient-a" patientName="بیمار" grants={[read]}/>);
  await screen.findByText('معوق');
  assert.equal(screen.queryByRole('button', { name: 'پرداخت کل برنامه' }), null);
  assert.equal(screen.queryByRole('button', { name: 'ایجاد برنامه اقساط' }), null);
  assert.equal(eligibleCalls, 0);
});

test('creates a patient-specific plan with validated chronological Jalali due dates', async () => {
  let refreshed = 0;
  render(<ApiPatientInstallmentsPanel patientId="patient-a" patientName="بیمار" grants={[read, create]} onRecorded={() => { refreshed++; }}/>);
  fireEvent.click(screen.getByRole('button', { name: 'ایجاد برنامه اقساط' }));
  await waitFor(() => assert.equal(eligibleCalls, 1));
  await screen.findByRole('option', { name: /obligati/ });
  fireEvent.change(screen.getByLabelText('بدهی قابل تقسیط'), { target: { value: 'obligation-a' } });
  fireEvent.click(screen.getByRole('button', { name: 'افزودن قسط' }));
  fireEvent.change(screen.getByLabelText('سررسید ۱ (شمسی)'), { target: { value: '۱۴۰۵/۱۰/۰۱' } });
  fireEvent.change(screen.getByLabelText('سررسید ۲ (شمسی)'), { target: { value: '۱۴۰۵/۱۰/۰۱' } });
  fireEvent.click(screen.getByRole('button', { name: 'ثبت برنامه اقساط' }));
  await screen.findByRole('alert');
  assert.equal(createCalls.length, 0);
  fireEvent.change(screen.getByLabelText('سررسید ۲ (شمسی)'), { target: { value: '۱۴۰۵/۱۱/۰۱' } });
  fireEvent.click(screen.getByRole('button', { name: 'ثبت برنامه اقساط' }));
  await waitFor(() => assert.equal(refreshed, 1));
  assert.deepEqual(createCalls[0], { patientId: 'patient-a', input: { obligation_entry_id: 'obligation-a', due_dates: ['2026-12-22', '2027-01-21'] } });
});

for (const [label, expectedRow, amount] of [
  ['پرداخت قسط ۱', 'row-a', 2000],
  ['پرداخت کل برنامه', null, 5000],
] as const) {
  test('uses the installment payment API for ' + label, async () => {
    let refreshed = 0;
    render(<ApiPatientInstallmentsPanel patientId="patient-a" patientName="بیمار" grants={[read, ...pay]} onRecorded={() => { refreshed++; }}/>);
    fireEvent.click(await screen.findByRole('button', { name: label }));
    await waitFor(() => assert.equal((screen.getByRole('button', { name: 'ثبت دریافت وجه' }) as HTMLButtonElement).disabled, false));
    fireEvent.click(screen.getByRole('button', { name: 'ثبت دریافت وجه' }));
    await screen.findByText('دریافت وجه با موفقیت در سرور ثبت شد.');
    assert.equal(payCalls.length, 1);
    assert.equal(payCalls[0].patientId, 'patient-a');
    assert.equal(payCalls[0].planId, 'plan-a');
    assert.equal(payCalls[0].input.revision_id, 'revision-a');
    assert.equal(payCalls[0].input.installment_id, expectedRow);
    assert.equal(payCalls[0].input.cash_amount_rial, amount);
    assert.ok(payCalls[0].input.source_key);
    assert.equal('patient_id' in payCalls[0].input, false);
    assert.equal(refreshed, 1);
  });
}
