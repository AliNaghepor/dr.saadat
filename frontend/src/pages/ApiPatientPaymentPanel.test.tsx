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
mock.module('../api/finance', { namedExports: { financeApi, patientFinanceApi: {} } });
mock.module('../utils/ids', {
  namedExports: { createRecordId: (prefix: string) => `${prefix}_stable-test-${++generatedKey}` },
});

const client = await import('../api/client');
let printPath = '';
mock.module('../api/client', {namedExports: {...client, apiRequest: async (path: string) => {
  printPath = path;
  return {clinic:{name:'Clinic'}, rows:{reference:'receipt-server-001'}};
}}});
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
  assert.ok(await screen.findByText(/نتیجه پرداخت هنوز/));
  assert.equal(cashInput.matches(':disabled'), true);
  assert.ok(screen.getByRole('button', { name: 'ثبت دریافت وجه' }));

  fireEvent.click(screen.getByRole('button', { name: 'ثبت دریافت وجه' }));
  await waitFor(() => assert.ok(screen.getByText('دریافت وجه با موفقیت در سرور ثبت شد.')));

  assert.equal(paymentCalls.length, 2);
  assert.deepEqual(paymentCalls[1], paymentCalls[0]);
  assert.equal(paymentCalls[0].source_key, 'patient-payment_stable-test-1');
  assert.equal(screen.queryByRole('button', {name:'چاپ'}), null);
});

test('prints only the server-confirmed patient receipt', async () => {
  failuresRemaining = 0;
  render(
    <ApiPatientPaymentPanel
      patientId="patient-001"
      patientName="بیمار آزمایشی"
      canPrint canReadChannels={false}
      onClose={() => undefined}
    />,
  );

  Object.defineProperty(document, 'fonts', {value:{ready: Promise.resolve()}, configurable:true});
  let printed = '';
  const print = mock.method(window, 'print', () => {printed = document.querySelector('.patient-payment-print')?.textContent ?? '';});
  assert.equal(screen.queryByRole('button',{name:'چاپ'}),null);
  fireEvent.change(screen.getByLabelText('نقدی (ریال)'), { target: { value: '2500' } });
  fireEvent.click(screen.getByRole('button', { name: 'ثبت دریافت وجه' }));
  await waitFor(() => assert.ok(screen.getByText('دریافت وجه با موفقیت در سرور ثبت شد.')));

  fireEvent.click(screen.getByRole('button', { name: 'چاپ' }));
  await waitFor(() => assert.equal(print.mock.callCount(), 1));
  assert.equal(printPath, 'api/v1/patients/patient-001/print/?kind=payment&id=ledger-receipt-001'); assert.match(printed,/receipt-server-۰۰۱/);
});
