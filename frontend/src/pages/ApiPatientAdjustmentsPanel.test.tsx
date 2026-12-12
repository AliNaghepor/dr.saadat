import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';

const calls: Array<{ kind: string; patientId: string; input: Record<string, unknown> }> = [];
let fail = false;
let listCalls = 0;
mock.module('../api/finance', {
  namedExports: {
    patientFinanceApi: {
      listZeroReceipts: async () => {
        listCalls++;
        return { count: 0, next: null, previous: null, results: [] };
      },
      createZeroReceipt: async (patientId: string, input: Record<string, unknown>) => {
        calls.push({ kind: 'zero', patientId, input });
        if (fail) throw new Error('Network failed');
        return { id: 'zero-1', reason: input.reason, net_amount_rial: 0 };
      },
      createDiscount: async (patientId: string, input: Record<string, unknown>) => {
        calls.push({ kind: 'discount', patientId, input });
        return { id: 'discount-1' };
      },
    },
  },
});
mock.module('./PatientPrint', { namedExports: { PatientPrint: () => null } });
const { ApiPatientAdjustmentsPanel } = await import('./ApiPatientAdjustmentsPanel');
afterEach(() => {
  cleanup();
  calls.length = 0;
  fail = false;
  listCalls = 0;
});

test('read permission alone never enables adjustment commands', async () => {
  render(<ApiPatientAdjustmentsPanel patientId="patient-a" grants={['finance.view_zero_receipt']}/>);
  await screen.findByText('رسیدی برای نمایش وجود ندارد.');
  assert.equal(listCalls, 1);
  assert.equal(screen.queryByRole('button', { name: 'ثبت عملیات' }), null);
  assert.equal(calls.length, 0);
});

test('zero receipt retries preserve the operation key and do not send a payment amount', async () => {
  fail = true;
  let refreshed = 0;
  render(<ApiPatientAdjustmentsPanel patientId="patient-a" grants={['finance.create_zero_receipt']} onRecorded={() => { refreshed++; }}/>);
  fireEvent.change(screen.getByLabelText('علت عملیات'), { target: { value: 'خدمت رایگان' } });
  fireEvent.click(screen.getByRole('button', { name: 'ثبت عملیات' }));
  await screen.findByRole('alert');
  assert.equal(calls.length, 1);
  assert.equal(calls[0].patientId, 'patient-a');
  assert.equal(calls[0].input.reason, 'خدمت رایگان');
  assert.ok(calls[0].input.source_key);
  assert.equal('amount_rial' in calls[0].input, false);
  assert.equal(refreshed, 0);
  fail = false;
  fireEvent.click(await screen.findByRole('button', { name: 'تلاش مجدد' }));
  await screen.findByText('رسید صفر ثبت شد؛ مانده حساب تغییر نکرد.');
  assert.deepEqual(calls[1].input, calls[0].input);
  assert.equal(refreshed, 1);
  assert.equal(listCalls, 0);
});

test('discount applies only to ordinary debt and refreshes the patient summary', async () => {
  let refreshed = 0;
  render(<ApiPatientAdjustmentsPanel patientId="patient-b" grants={['finance.apply_patient_discount']}
    summary={{ balance_rial: 8000, installment_remaining_rial: 6000, non_installment_debt_rial: 2000 }}
    onRecorded={() => { refreshed++; }}/>);
  fireEvent.change(screen.getByLabelText('علت عملیات'), { target: { value: 'تأیید مدیر' } });
  fireEvent.change(screen.getByLabelText('مبلغ تخفیف (ریال)'), { target: { value: '2001' } });
  assert.equal((screen.getByRole('button', { name: 'ثبت عملیات' }) as HTMLButtonElement).disabled, true);
  fireEvent.change(screen.getByLabelText('مبلغ تخفیف (ریال)'), { target: { value: '۲۰۰۰' } });
  fireEvent.click(screen.getByRole('button', { name: 'ثبت عملیات' }));
  await waitFor(() => assert.equal(refreshed, 1));
  assert.equal(calls.length, 1);
  assert.equal(calls[0].kind, 'discount');
  assert.equal(calls[0].input.amount_rial, 2000);
});
