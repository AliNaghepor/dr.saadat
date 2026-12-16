import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, render, screen, within } from '@testing-library/react';
import type { ApiPatientPaymentListEntry } from '../api/finance';

mock.module('./PatientPrint', {namedExports:{ PatientPrint: () => <button type="button">چاپ رسید</button> }});
const { ApiRecentPaymentsTable } = await import('./ApiRecentPaymentsTable');
afterEach(cleanup);

const row: ApiPatientPaymentListEntry = {
  tracking_serial:42, ledger_entry_id:'example-private-ledger-key', patient_id:'p', patient_file_number:'7',
  patient_name:'بیمار آزمایشی', amount_rial:1250000, cash_amount_rial:250000, card_amount_rial:1000000, transfer_amount_rial:0,
  payment_channel_id:'a', payment_channel_name:'کارت‌خوان مطب', tracking_number:'235', bank_account_channel_id:null,
  bank_account_name:null, payment_reference:'', created_by:'صندوق‌دار آزمایشی', created_at:'2026-12-11T13:02:00Z',
};

test('shows short receipt number and patient name; respects reprint grant', () => {
  const view=render(<ApiRecentPaymentsTable entries={[row]} canPrint={false}/>);
  const table=screen.getByRole('table',{name:'فهرست پرداخت‌های بیماران'});
  assert.ok(within(table).getByText('۴۲'));
  assert.ok(within(table).getByText('بیمار آزمایشی'));
  assert.ok(within(table).getByText('۱٬۲۵۰٬۰۰۰'));
  assert.ok(within(table).getByText('۲۳۵'));
  assert.equal(within(table).queryByText(row.ledger_entry_id),null);
  assert.equal(within(table).queryByRole('button',{name:'چاپ رسید'}),null);
  view.rerender(<ApiRecentPaymentsTable entries={[row]} canPrint/>);
  assert.ok(within(table).getByRole('button',{name:'چاپ رسید'}));
});
