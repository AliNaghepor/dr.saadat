import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';

let permissions: string[] = ['patients.read'];
let listResult = {
  count: 1,
  next: null,
  previous: null,
  results: [{
    id: 'patient-001',
    file_number: 123,
    first_name: 'آزمایشی',
    last_name: 'بیمار',
    gender: 'unspecified',
    mobile: '09120000000',
    primary_doctor: null,
  }],
};
let listError: Error | null = null;
let createCalls: Array<Record<string, unknown>> = [];
let listCalls: Array<Record<string, unknown>> = [];

const patientsApi = {
  list: async (params: Record<string, unknown>) => {
    listCalls.push(params);
    if (listError) throw listError;
    return listResult;
  },
  get: async () => { throw new Error('Unexpected patientsApi.get call'); },
  create: async (payload: Record<string, unknown>) => {
    createCalls.push(payload);
    return {id: 'patient-new', file_number: 124};
  },
  update: async () => { throw new Error('Unexpected patientsApi.update call'); },
};

mock.module('../api/patients', {
  namedExports: { patientsApi },
});
mock.module('../context/ClinicContext', {
  namedExports: {
    useClinic: () => ({
      currentUser: { apiPermissionCodes: permissions },
    }),
  },
});
mock.module('./ApiDentalChartPanel', {
  namedExports: { ApiDentalChartPanel: () => null },
});
mock.module('./ApiTreatmentSessionsPanel', {
  namedExports: { ApiTreatmentSessionsPanel: () => null },
});
mock.module('./ApiPatientPaymentPanel', {
  namedExports: { ApiPatientPaymentPanel: () => null },
});

const { ApiPatientsPage } = await import('./ApiPatientsPage');

afterEach(() => {
  cleanup();
  permissions = ['patients.read'];
  listError = null;
  listCalls = [];
  createCalls = [];
  listResult = {
    count: 1,
    next: null,
    previous: null,
    results: [{
      id: 'patient-001',
      file_number: 123,
      first_name: 'آزمایشی',
      last_name: 'بیمار',
      gender: 'unspecified',
      mobile: '09120000000',
      primary_doctor: null,
    }],
  };
});

test('blocks the patient directory when patients.read is missing', () => {
  permissions = ['patients.create'];

  render(<ApiPatientsPage />);

  assert.match(screen.getByRole('alert').textContent || '', /patients\.read/);
  assert.equal(listCalls.length, 0);
});

test('loads patients and applies the submitted search query to the API request', async () => {
  render(<ApiPatientsPage />);

  assert.ok(await screen.findByText('آزمایشی بیمار'));
  await waitFor(() => assert.equal(listCalls.length, 1));
  assert.deepEqual(listCalls[0], {
    q: undefined,
    page: 1,
    page_size: 10,
    ordering: 'file_number',
  });

  fireEvent.change(screen.getByPlaceholderText(/جستجو بر اساس نام/), {
    target: { value: 'آزمایشی' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'جستجو' }));

  await waitFor(() => assert.equal(listCalls.length, 2));
  assert.equal(listCalls[1].q, 'آزمایشی');
  assert.equal(listCalls[1].page, 1);
});

test('renders an accessible error when the patient API request fails', async () => {
  listError = new Error('ارتباط با سرور برقرار نشد');

  render(<ApiPatientsPage />);

  assert.match(
    (await screen.findByRole('alert')).textContent || '',
    /دریافت فهرست بیماران ناموفق بود/,
  );
});


test('opens patient creation in the main workspace without a modal and returns to list', async () => {
  permissions = ['patients.read', 'patients.create'];
  render(<ApiPatientsPage />);
  await screen.findByText('آزمایشی بیمار');
  fireEvent.click(screen.getByRole('button', {name: 'ایجاد پرونده بیمار'}));
  assert.ok(screen.getByRole('heading', {name: 'ایجاد پرونده بیمار'}));
  assert.equal(screen.queryByRole('dialog'), null);
  const form = screen.getByRole('form', {name: 'ایجاد پرونده بیمار'});
  assert.equal(form.closest('.fixed'), null);
  assert.equal(screen.queryByText('آزمایشی بیمار'), null);
  fireEvent.click(screen.getByRole('button', {name: 'بازگشت به فهرست بیماران'}));
  assert.ok(screen.getByText('آزمایشی بیمار'));
  assert.equal(createCalls.length, 0);
});

test('shows missing identity fields and saves through the real patient API contract', async () => {
  permissions = ['patients.read', 'patients.create'];
  render(<ApiPatientsPage />);
  await screen.findByText('آزمایشی بیمار');
  fireEvent.click(screen.getByRole('button', {name: 'ایجاد پرونده بیمار'}));
  fireEvent.submit(screen.getByRole('form', {name: 'ایجاد پرونده بیمار'}));
  assert.match(screen.getByRole('alert').textContent || '', /نام بیمار الزامی است/);
  assert.equal(createCalls.length, 0);
  fireEvent.change(screen.getByLabelText('نام *'), {target:{value:'بیمار'}});
  fireEvent.change(screen.getByLabelText('نام خانوادگی *'), {target:{value:'جدید'}});
  fireEvent.change(screen.getByLabelText('شناسه جایگزین'), {target:{value:'TEST-001'}});
  fireEvent.submit(screen.getByRole('form', {name:'ایجاد پرونده بیمار'}));
  await waitFor(() => assert.equal(createCalls.length,1));
  assert.equal(createCalls[0].alternate_identifier,'TEST-001');
  assert.ok(await screen.findByText(/پرونده بیمار با موفقیت ایجاد شد/));
});
