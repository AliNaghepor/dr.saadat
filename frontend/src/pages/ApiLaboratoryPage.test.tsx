import test from 'node:test';
import { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';

let grants = ['patients.read', 'treatments.lab.read', 'treatments.lab.create'];
let readOnly = false;
let selected = 'dashboard';
afterEach(() => {cleanup();readOnly=false;grants=['patients.read','treatments.lab.read','treatments.lab.create'];});
mock.module('../context/ClinicContext', { namedExports: { useClinic: () => ({ currentUser: { authorizationSource: 'api', role: 'manager', apiPermissionCodes: grants }, isFeatureLocked: () => false }) } });
mock.module('../context/ClinicNavigationContext', { namedExports: { useClinicNavigation: () => ({ activeModule: selected, setActiveModule: (id: string) => { selected = id; } }) } });
mock.module('../components/auth/ApiLicenseActivation', { namedExports: { useApiLicenseStatus: () => ({ read_only: readOnly }) } });
const board = async () => ({ count: 0, results: [], next: null, clinic_today: '2026-12-13', counts: {total:0,waiting:0,today:0,overdue:0}, laboratories:[], work_types:[] });
mock.module('../api/laboratory', { namedExports: { LABORATORY_CHANGED: 'laboratory-changed', laboratoryApi: { board } } });
mock.module('../api/patients', { namedExports: { patientsApi: { list: async () => ({ results: [{id:'p',first_name:'بیمار',last_name:'نمونه',file_number:'123',national_id:'1234567890',mobile:'09000000000'}] }) } } });
Object.defineProperty(window.HTMLDialogElement.prototype,'showModal',{configurable:true,value:function(this:HTMLDialogElement){this.setAttribute('open','');}});
Object.defineProperty(window.HTMLDialogElement.prototype,'close',{configurable:true,value:function(this:HTMLDialogElement){this.removeAttribute('open');}});
const { Sidebar } = await import('../components/layout/Sidebar');
const { ApiLaboratoryPage } = await import('./ApiLaboratoryPage');

test('sidebar opens dedicated laboratory workspace with patient selection and actual order panel', async () => {
  render(<Sidebar/>);
  fireEvent.click(screen.getByRole('button', { name: 'لابراتوار' }));
  assert.equal(selected, 'laboratory');
  render(<ApiLaboratoryPage/>);
  assert.ok(await screen.findByText('سفارشی برای نمایش وجود ندارد.'));
  fireEvent.click(screen.getByRole('button', { name: 'ثبت ارسال جدید' }));
  const dialog = screen.getByRole('dialog',{name:'ثبت ارسال جدید'});
  fireEvent.change(screen.getByRole('searchbox',{name:'بیمار'}),{target:{value:'نمونه'}});
  fireEvent.click(await screen.findByRole('button',{name:'انتخاب بیمار نمونه'}));
  assert.match(dialog.textContent??'',/۱۲۳۴۵۶۷۸۹۰/);
  assert.match(dialog.textContent??'',/۰۹۰۰۰۰۰۰۰۰۰/);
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