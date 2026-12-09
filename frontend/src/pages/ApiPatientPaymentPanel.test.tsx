import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';

let paymentCalls: Array<Record<string, unknown>> = [];
let failuresRemaining = 1;

const financeApi = {
  listPaymentChannels: async () => ({ count: 0, next: null, previous: null, results: [] }),
  recordPatientPayment: async (input: Record<string, unknown>) => {
    paymentCalls.push(input);
    if (failuresRemaining > 0) {
      failuresRemaining -= 1;
      throw new TypeError('Failed to fetch');
    }
    return {
      ledger_entry_id: 'ledger-receipt-001',
      patient_id: 'patient-001',
      amount_rial: 2500,
      cash_amount_rial: 2500,
      card_amount_rial: 0,
      transfer_amount_rial: 0,
      payment_channel_id: null,
      tracking_number: '',
      bank_account_channel_id: null,
      payment_reference: '',
      cashbox_movement_id: 'movement-001',
      created_at: '2026-12-08T10:30:00Z',
    };
  },
};

let generatedKey = 0;
mock.module('../api/finance', { namedExports: { financeApi } });
mock.module('../utils/ids', {
  namedExports: { createRecordId: (prefix: string) => `${prefix}_stable-test-${++generatedKey}` },
});

const { ApiPatientPaymentPanel } = await import('./ApiPatientPaymentPanel');

afterEach(() => {
  cleanup();
  paymentCalls = [];
  failuresRemaining = 1;
  generatedKey = 0;
  mock.restoreAll();
});

test('locks an uncertain payment and retries the exact same idempotent request', async () => {
  render(
    <ApiPatientPaymentPanel
      patientId="patient-001"
      patientName="بیمار آزمایشی"
      canReadChannels={false}
      onClose={() => undefined}
    />,
  );

  const cashInput = screen.getByLabelText('نقدی (ریال)') as HTMLInputElement;
  fireEvent.change(cashInput, { target: { value: '2500' } });
  fireEvent.click(screen.getByRole('button', { name: 'ثبت دریافت وجه' }));

  await waitFor(() => assert.equal(paymentCalls.length, 1));
  assert.match((await screen.findByRole('alert')).textContent || '', /نتیجه ثبت از سرور مشخص نیست/);
  assert.equal(cashInput.disabled, true);
  assert.ok(screen.getByRole('button', { name: 'ارسال مجدد همان درخواست' }));

  fireEvent.click(screen.getByRole('button', { name: 'ارسال مجدد همان درخواست' }));
  await waitFor(() => assert.ok(screen.getByText('رسید دریافت وجه بیمار')));

  assert.equal(paymentCalls.length, 2);
  assert.deepEqual(paymentCalls[1], paymentCalls[0]);
  assert.equal(paymentCalls[0].source_key, 'patient-payment_stable-test-1');
  assert.ok(screen.getByText('ledger-receipt-001'));
});

test('prints only the server-confirmed patient receipt', async () => {
  failuresRemaining = 0;
  render(
    <ApiPatientPaymentPanel
      patientId="patient-001"
      patientName="بیمار آزمایشی"
      canReadChannels={false}
      onClose={() => undefined}
    />,
  );

  const print = mock.method(window, 'print', () => undefined);
  fireEvent.change(screen.getByLabelText('نقدی (ریال)'), { target: { value: '2500' } });
  fireEvent.click(screen.getByRole('button', { name: 'ثبت دریافت وجه' }));
  await waitFor(() => assert.ok(screen.getByText('رسید دریافت وجه بیمار')));

  fireEvent.click(screen.getByRole('button', { name: 'چاپ رسید' }));
  assert.equal(print.mock.callCount(), 1);
  assert.equal(document.querySelector('.patient-payment-receipt-print')?.classList.contains('print-surface'), true);
});
