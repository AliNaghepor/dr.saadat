import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { LicenseStatus } from './ApiLicenseStatusContext';

let status: LicenseStatus;
let statusFailure = false;
const activationBodies: unknown[] = [];
mock.module('../../api/client', { namedExports: {
  apiRequest: async (path: string, init?: RequestInit) => {
    if (path === 'api/v1/license/activate/') activationBodies.push(init?.body);
    if (path === 'api/v1/license/status/' && statusFailure) throw new Error('test host unavailable');
    return status;
  },
  formatApiError: (_error: unknown, fallback: string) => fallback,
  LICENSE_ACCESS_DENIED_EVENT: 'clinic:license-access-denied',
} });
mock.module('../layout/WindowFrame', { namedExports: { WindowFrame: () => null } });
const { ApiLicenseActivation } = await import('./ApiLicenseActivationProvider');
const { useApiLicenseStatus } = await import('./ApiLicenseStatusContext');
function Workspace() {
  const license = useApiLicenseStatus();
  return <button onClick={license?.requestRenewal}>تمدید</button>;
}
afterEach(() => { cleanup(); activationBodies.length = 0; statusFailure = false; });

test('valid license renewal shows current status, deadline and return action', async () => {
  status = { licensed: true, reason: 'valid', installation_id: 'test-installation', authorization_valid_until: '2027-01-01T00:00:00Z' };
  render(<ApiLicenseActivation><Workspace /></ApiLicenseActivation>);
  fireEvent.click(await screen.findByRole('button', { name: 'تمدید' }));
  assert.ok(screen.getByRole('heading', { name: 'تمدید اعتبار آفلاین' }));
  assert.ok(screen.getByText('مجوز فعلی معتبر است.'));
  assert.ok(screen.getByText(/پایان اعتبار فعلی:/));
  assert.ok(screen.getByLabelText('محتوای فایل مجوز تمدید امضاشده'));
  fireEvent.click(screen.getByRole('button', { name: 'بازگشت به برنامه' }));
  assert.ok(screen.getByRole('button', { name: 'تمدید' }));
});

test('read-only license can open renewal without implying activation or valid writes', async () => {
  status = { licensed: false, read_only: true, reason: 'offline_window_expired', installation_id: 'test-installation' };
  render(<ApiLicenseActivation><Workspace /></ApiLicenseActivation>);
  fireEvent.click(await screen.findByRole('button', { name: 'تمدید' }));
  assert.ok(screen.getByText('بازه اعتبار آفلاین پایان یافته است.'));
  assert.ok(screen.getByRole('heading', { name: 'تمدید اعتبار آفلاین' }));
  assert.equal(screen.queryByText('مجوز فعلی معتبر است.'), null);
});

test('missing license stays on activation and cannot return to workspace', async () => {
  status = { licensed: false, reason: 'activation_required', installation_id: 'test-installation' };
  render(<ApiLicenseActivation><Workspace /></ApiLicenseActivation>);
  assert.ok(await screen.findByText('هنوز مجوزی برای این نصب ثبت نشده است.'));
  assert.ok(screen.getByRole('heading', { name: 'فعال‌سازی مدیریت مطب دکتر سعادت' }));
  assert.equal(screen.queryByRole('button', { name: 'بازگشت به برنامه' }), null);
});


test('renewal shows independent signed deadlines and does not erase duplicate JSON keys', async () => {
  status = {
    licensed: false, read_only: true, reason: 'offline_window_expired',
    installation_id: 'test-installation', license_offline_valid_until: '2027-12-09T00:00:00Z',
    revocation_valid_until: '2026-12-10T00:00:00Z',
    authorization_valid_until: '2026-12-10T00:00:00Z',
  };
  render(<ApiLicenseActivation><Workspace /></ApiLicenseActivation>);
  fireEvent.click(await screen.findByRole('button', { name: 'تمدید' }));
  assert.ok(screen.getByText('اعتبار خود لایسنس'));
  assert.ok(screen.getByText('اعتبار فهرست امضاشده ابطال'));
  assert.ok(screen.getByText(/اطلاعات مطب حذف نمی‌شوند/));
  const raw = '{"payload":{"x":1,"x":2}}';
  const file = new File([raw], 'license.json', { type: 'application/json' });
  Object.defineProperty(file, 'arrayBuffer', {
    value: async () => new TextEncoder().encode(raw).buffer,
  });
  fireEvent.change(screen.getByLabelText('انتخاب فایل license.json'), { target: { files: [file] } });
  await waitFor(() => assert.equal((screen.getByLabelText('محتوای فایل مجوز تمدید امضاشده') as HTMLTextAreaElement).value, raw));
  fireEvent.change(screen.getByLabelText('مجوز ثبت Host (دریافت از مسئول نصب)'), { target: { value: 'test-authorization' } });
  fireEvent.click(screen.getByRole('button', { name: 'ثبت تمدید اعتبار' }));
  await waitFor(() => assert.deepEqual(activationBodies, [raw]));
});

test('startup transport failure is not presented as license activation and can be retried', async () => {
  statusFailure = true;
  status = { licensed: true, reason: 'valid' };
  render(<ApiLicenseActivation><p>پرونده آزمایشی</p></ApiLicenseActivation>);
  await screen.findByRole('heading', {name: 'ارتباط با میزبان برقرار نشد'});
  assert.equal(screen.queryByText('پرونده آزمایشی'), null);
  assert.equal(screen.queryByRole('textbox'), null);
  statusFailure = false;
  fireEvent.click(screen.getByRole('button', {name: 'بررسی دوباره اتصال'}));
  await screen.findByText('پرونده آزمایشی');
  assert.deepEqual(activationBodies, []);
});
