import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { OperationNoticeContext } from '../context/operationNotice';

const calls: number[] = [];
const submitted: Array<{ insurer: string; refs: string[]; sentOn?: string }> = [];
const searches: (string | undefined)[] = [];
let count = 2;
const rows = ['r1', 'r2'].map(id => ({
  referral_id: id, referral_number: id, service_count: 2, claimed_amount_rial: '250',
  patient: { full_name: 'بیمار نمونه', file_number: '1' },
  referral_issued_on: '2026-03-21',
  patient_physical_receipt: { before: true, after: false, cbct: true },
}));

mock.module('../api/insuranceClaimQueue', { namedExports: {
  CLAIM_QUEUE_BATCH_LIMIT: 100,
  insuranceClaimQueueApi: {
    list: async (_insurer: string, page: number, query?: string) => {
      calls.push(page);
      searches.push(query);
      return { results: [rows[page - 1]], count, next: page === 1 ? 'page=2' : null, previous: null };
    },
    submit: async (insurer: string, refs: string[], sentOn?: string) => {
      submitted.push({ insurer, refs, ...(sentOn ? { sentOn } : {}) });
      return { tracking_code: 'INS-TEST' };
    },
  },
} });
const { InsuranceClaimQueue } = await import('./InsuranceClaimQueue');

afterEach(() => { cleanup(); count = 2; calls.length = 0; submitted.length = 0; searches.length = 0; });

test('selects across pages, confirms, and creates exactly one local batch', async () => {
  const notices: (string | number)[] = [];
  render(<OperationNoticeContext.Provider value={notice => notices.push(notice.reference)}><InsuranceClaimQueue insurerId="insurer-a" canCreate /></OperationNoticeContext.Provider>);
  await screen.findByText('r1');
  fireEvent.click(screen.getByRole('button', { name: 'انتخاب همهٔ صفحات' }));
  await screen.findByText('۲ معرفی‌نامه انتخاب شده');
  assert.deepEqual(calls, [1, 1, 2]);
  assert.deepEqual(submitted, []);
  fireEvent.click(screen.getByRole('button', { name: 'ثبت بستهٔ بیمه' }));
  fireEvent.click(screen.getByRole('button', { name: 'تأیید ثبت بسته' }));
  await screen.findByText(/چیزی برای بیمه‌گر ارسال نشد/);
  assert.deepEqual(submitted, [{ insurer: 'insurer-a', refs: ['r1', 'r2'] }]);
  assert.deepEqual(notices, ['INS-TEST']);
});

test('passes an explicitly selected Jalali send date as Gregorian ISO', async () => {
  render(<InsuranceClaimQueue insurerId="insurer-a" canCreate />);
  await screen.findByText('r1');
  fireEvent.click(screen.getByRole('checkbox', { name: /r1/ }));
  fireEvent.click(screen.getByRole('button', { name: 'ثبت بستهٔ بیمه' }));
  fireEvent.click(screen.getByRole('button', { name: /تاریخ ارسال ثبت‌شده/ }));
  fireEvent.click(screen.getByRole('button', { name: 'امروز' }));
  fireEvent.click(screen.getByRole('button', { name: 'تأیید ثبت بسته' }));
  await screen.findByText(/چیزی برای بیمه‌گر ارسال نشد/);
  assert.match(submitted[0].sentOn ?? '', /^\d{4}-\d{2}-\d{2}$/);
});

test('refuses selecting more than the batch limit instead of truncating', async () => {
  count = 101;
  render(<InsuranceClaimQueue insurerId="insurer-a" canCreate />);
  await screen.findByText('r1');
  fireEvent.click(screen.getByRole('button', { name: 'انتخاب همهٔ صفحات' }));
  assert.match((await screen.findByRole('alert')).textContent ?? '', /حداکثر ۱۰۰/);
  assert.deepEqual(calls, [1]);
  await waitFor(() => assert.deepEqual(submitted, []));
});

test('shows actual issue date and physical receipt flags; select all ignores search', async () => {
  render(<InsuranceClaimQueue insurerId="insurer-a" canCreate />);
  await screen.findByText('عکس قبل: دریافت شده');
  assert.ok(screen.getByText('عکس بعد: ثبت نشده'));
  assert.ok(screen.getByText('CBCT: دریافت شده'));
  assert.match(screen.getByText(/۱۴۰۵\/۰۱\/۰۱/).textContent ?? '', /۱۴۰۵/);
  fireEvent.change(screen.getByRole('textbox', { name: 'جست‌وجوی صف' }), { target: { value: 'r1' } });
  fireEvent.click(screen.getByRole('button', { name: /^جست‌وجو$/ }));
  await waitFor(() => assert.equal(searches.at(-1), 'r1'));
  fireEvent.click(screen.getByRole('button', { name: 'انتخاب همهٔ صفحات' }));
  await screen.findByText('۲ معرفی‌نامه انتخاب شده');
  assert.deepEqual(searches.slice(-2), [undefined, undefined]);
});
