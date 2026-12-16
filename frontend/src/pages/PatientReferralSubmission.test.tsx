import test, { afterEach, beforeEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';

let sent = false;
let rejectRevert = false;
const requests: Array<[string, unknown]> = [];
const originalFormData = globalThis.FormData;
beforeEach(() => { globalThis.FormData = window.FormData; });
afterEach(() => {
  globalThis.FormData = originalFormData;
  cleanup();
  sent = false;
  rejectRevert = false;
  requests.length = 0;
});

const client = await import('../api/client');
mock.module('../api/client', { namedExports: {
  ...client,
  formatApiError: (_: unknown, fallback: string) => fallback,
  apiRequest: async (path: string, options?: RequestInit) => {
    if (options?.method === 'POST') {
      requests.push([path, JSON.parse(String(options.body))]);
      if (rejectRevert && path.endsWith('/revert/')) throw new Error('Already batched');
      sent = path.endsWith('/submit/');
      return {};
    }
    return [{ id: 'ref-1', insurer_name: 'بیمه نمونه', referral_number: 'QA-1',
      franchise_percent: '20', cap_amount_rial: 1000, remaining_cap_rial: 400,
      alerts: [], is_sent: sent, available_for_service: !sent }];
  },
} });

const { PatientReferralsPanel } = await import('./PatientRecordWorkspace');
const panel = { id: 'patient-1', canPrint: false, canUpdate: false, canCreate: false };

test('submission requires confirmation and only revert permission exposes the reverse action', async () => {
  render(<PatientReferralsPanel {...panel} canSubmit />);
  fireEvent.click(await screen.findByRole('button', { name: 'آماده‌سازی برای ارسال' }));
  assert.deepEqual(requests, []);
  fireEvent.change(screen.getByRole('textbox', { name: 'یادداشت (اختیاری)' }), { target: { value: 'بررسی شد' } });
  fireEvent.click(screen.getByRole('button', { name: 'تأیید و انتقال به صف' }));
  assert.ok(await screen.findByText('آمادهٔ صورت‌حساب'));
  assert.deepEqual(requests, [['api/v1/insurance/referrals/ref-1/submit/', { note: 'بررسی شد' }]]);
  assert.equal(screen.queryByRole('button', { name: 'بازگرداندن برای ویرایش' }), null);
});

test('server refusal to revert keeps the referral submitted and visible', async () => {
  sent = true;
  rejectRevert = true;
  render(<PatientReferralsPanel {...panel} canRevert />);
  fireEvent.click(await screen.findByRole('button', { name: 'بازگرداندن برای ویرایش' }));
  fireEvent.click(screen.getByRole('button', { name: 'تأیید بازگرداندن' }));
  assert.ok(await screen.findByRole('alert'));
  assert.ok(screen.getByText('آمادهٔ صورت‌حساب'));
  assert.deepEqual(requests, [['api/v1/insurance/referrals/ref-1/revert/', { note: '' }]]);
});

test('a read-only viewer has no submission controls', async () => {
  render(<PatientReferralsPanel {...panel} />);
  assert.ok(await screen.findByText('QA-1'));
  assert.equal(screen.queryByRole('button', { name: 'آماده‌سازی برای ارسال' }), null);
});
