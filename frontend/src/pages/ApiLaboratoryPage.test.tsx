import test from 'node:test';
import { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';

let grants = ['patients.read', 'treatments.lab.read', 'treatments.lab.create'];
let readOnly = false;
let selected = 'dashboard';
afterEach(() => cleanup());
mock.module('../context/ClinicContext', { namedExports: { useClinic: () => ({ currentUser: { authorizationSource: 'api', role: 'manager', apiPermissionCodes: grants }, isFeatureLocked: () => false }) } });
mock.module('../context/ClinicNavigationContext', { namedExports: { useClinicNavigation: () => ({ activeModule: selected, setActiveModule: (id: string) => { selected = id; } }) } });
mock.module('../components/auth/ApiLicenseActivation', { namedExports: { useApiLicenseStatus: () => ({ read_only: readOnly }) } });
mock.module('../components/common/PatientQuickPicker', { namedExports: { PatientQuickPicker: ({ onPick }: { onPick: (p: object) => void }) => <button onClick={() => onPick({ id: 'p', first_name: 'بیمار', last_name: 'نمونه' })}>انتخاب نمونه</button> } });
mock.module('../api/laboratory', { namedExports: { LABORATORY_CHANGED: 'laboratory-changed', laboratoryApi: { list: async () => ({ count: 0, results: [], next: null }) } } });
const { Sidebar } = await import('../components/layout/Sidebar');
const { ApiLaboratoryPage } = await import('./ApiLaboratoryPage');

test('sidebar opens dedicated laboratory workspace with patient selection and actual order panel', async () => {
  render(<Sidebar/>);
  fireEvent.click(screen.getByRole('button', { name: 'لابراتوار' }));
  assert.equal(selected, 'laboratory');
  render(<ApiLaboratoryPage/>);
  assert.ok(await screen.findByText('سفارشی برای نمایش وجود ندارد.'));
  fireEvent.click(screen.getByRole('button', { name: 'ثبت ارسال جدید' }));
  fireEvent.click(screen.getByRole('button', { name: 'انتخاب نمونه' }));
  assert.ok(screen.getByRole('button', { name: 'ثبت ارسال جدید' }));
});

test('read-only keeps order visibility but removes patient picker and writes', async () => {
  readOnly = true;
  render(<ApiLaboratoryPage/>);
  assert.ok(await screen.findByText('سفارشی برای نمایش وجود ندارد.'));
  assert.equal(screen.queryByRole('button', { name: 'انتخاب نمونه' }), null);
  assert.equal(screen.queryByRole('button', { name: 'ثبت ارسال جدید' }), null);
});

test('permission missing denies both sidebar entry and direct page', () => {
  grants = ['patients.read'];
  render(<><Sidebar/><ApiLaboratoryPage/></>);
  assert.equal(screen.queryByRole('button', { name: 'لابراتوار' }), null);
  assert.ok(screen.getByRole('alert'));
});