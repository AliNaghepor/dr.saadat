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
let listCalls: Array<Record<string, unknown>> = [];

const patientsApi = {
  list: async (params: Record<string, unknown>) => {
    listCalls.push(params);
    if (listError) throw listError;
    return listResult;
  },
  get: async () => { throw new Error('Unexpected patientsApi.get call'); },
  create: async () => { throw new Error('Unexpected patientsApi.create call'); },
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
    /ارتباط با سرور برقرار نشد/,
  );
});

test('offers manual retry after a transient patient-list network failure', async () => {
  listError = new TypeError('ارتباط با سرور برقرار نشد');

  render(<ApiPatientsPage />);

  const retryButton = await screen.findByRole('button', { name: 'تلاش مجدد' });
  listError = null;
  fireEvent.click(retryButton);

  assert.ok(await screen.findByText('آزمایشی بیمار'));
  assert.equal(listCalls.length, 2);
});
