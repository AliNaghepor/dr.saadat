import test, { afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';

let permissions: string[] = ['workday.date.view'];
let workday: Record<string, unknown> = {
  id: 'workday-1',
  business_date: '2026-12-05',
  state: 'closed',
  opened_at: '2026-12-05T05:00:00Z',
  closed_at: '2026-12-05T14:00:00Z',
  closed_by_label_snapshot: 'مدیر آزمایشی',
  reopen_reason: '',
  latest_snapshot: {
    id: 'snapshot-1',
    version: 1,
    totals: {
      appointment_count: 12,
      performed_treatment_count: 7,
      patient_payment_amount_rial: 1250000,
      expense_amount_rial: 250000,
      cashbox_closing_balance_rial: 1000000,
    },
    sha256: 'a'.repeat(64),
    captured_at: '2026-12-05T14:00:00Z',
  },
};
let currentCalls = 0;
let closeCalls = 0;
let reopenCalls: Array<{ business_date: string; reason: string }> = [];

const workdaysApi = {
  current: async () => {
    currentCalls += 1;
    return workday;
  },
  byDate: async () => workday,
  close: async () => {
    closeCalls += 1;
    workday = { ...workday, state: 'closed' };
    return { business_date: '2026-12-05', state: 'closed', snapshot: (workday as any).latest_snapshot };
  },
  reopen: async (input: { business_date: string; reason: string }) => {
    reopenCalls.push(input);
    workday = { ...workday, state: 'open', reopen_reason: input.reason };
    return { business_date: input.business_date, state: 'open', reason: input.reason };
  },
};

const useClinic = () => ({
  currentUser: { apiPermissionCodes: permissions },
});

mock.module('../../api/workdays', { namedExports: { workdaysApi } });
mock.module('../../context/ClinicContext', { namedExports: { useClinic } });

const { ApiWorkdayModal } = await import('./ApiWorkdayModal');

function reset() {
  permissions = ['workday.date.view'];
  workday = {
    id: 'workday-1',
    business_date: '2026-12-05',
    state: 'closed',
    opened_at: '2026-12-05T05:00:00Z',
    closed_at: '2026-12-05T14:00:00Z',
    closed_by_label_snapshot: 'مدیر آزمایشی',
    reopen_reason: '',
    latest_snapshot: {
      id: 'snapshot-1',
      version: 1,
      totals: {
        appointment_count: 12,
        performed_treatment_count: 7,
        patient_payment_amount_rial: 1250000,
        expense_amount_rial: 250000,
        cashbox_closing_balance_rial: 1000000,
      },
      sha256: 'a'.repeat(64),
      captured_at: '2026-12-05T14:00:00Z',
    },
  };
  currentCalls = 0;
  closeCalls = 0;
  reopenCalls = [];
}

afterEach(() => {
  cleanup();
  reset();
});

test('does not request workday data without the explicit view permission', () => {
  permissions = [];
  render(<ApiWorkdayModal onClose={() => undefined} />);

  assert.match(screen.getByRole('alert').textContent || '', /workday\.date\.view/);
  assert.equal(currentCalls, 0);
});

test('loads and displays the server snapshot and its versioned totals', async () => {
  render(<ApiWorkdayModal onClose={() => undefined} />);

  assert.ok(await screen.findByText('روز بسته'));
  assert.ok(screen.getByText('مدیر آزمایشی'));
  assert.ok(screen.getByText('۱٬۲۵۰٬۰۰۰ ریال'));
  assert.ok(screen.getByText('SHA-256: ' + 'a'.repeat(64)));
  assert.equal(currentCalls, 1);
});

test('closes an open workday only through the server command and reloads status', async () => {
  permissions = ['workday.date.view', 'workday.close'];
  workday = { ...workday, state: 'open', closed_at: null, closed_by_label_snapshot: '', latest_snapshot: null };

  render(<ApiWorkdayModal onClose={() => undefined} />);

  const closeButton = await screen.findByRole('button', { name: /بستن روز کاری و ثبت snapshot/ });
  fireEvent.click(closeButton);

  await waitFor(() => assert.equal(closeCalls, 1));
  assert.ok(await screen.findByText('روز بسته'));
  assert.equal(currentCalls, 2);
});

test('requires a valid reason and sends the exact reopen command', async () => {
  permissions = ['workday.date.view', 'workday.reopen'];
  render(<ApiWorkdayModal onClose={() => undefined} />);

  const reopenButton = await screen.findByRole('button', { name: 'بازگشایی روز کاری' });
  fireEvent.click(reopenButton);
  assert.match(screen.getByRole('alert').textContent || '', /بین ۳ تا ۵۰۰/);
  assert.equal(reopenCalls.length, 0);

  fireEvent.change(screen.getByLabelText('دلیل بازگشایی (اجباری)'), {
    target: { value: 'اصلاح ثبت دریافت' },
  });
  fireEvent.click(reopenButton);

  await waitFor(() => assert.equal(reopenCalls.length, 1));
  assert.deepEqual(reopenCalls[0], {
    business_date: '2026-12-05',
    reason: 'اصلاح ثبت دریافت',
  });
  assert.ok(await screen.findByText('روز باز'));
});
