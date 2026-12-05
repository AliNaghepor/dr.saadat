import test, { mock } from 'node:test';
import assert from 'node:assert/strict';

const calls: Array<{ path: string; options?: RequestInit }> = [];
let response: unknown = {};

mock.module('./client', {
  namedExports: {
    apiRequest: async (path: string, options?: RequestInit) => {
      calls.push({ path, options });
      return response;
    },
  },
});

const { appointmentsApi } = await import('./appointments');

test('passes supported server-side appointment filters and pagination', async () => {
  calls.length = 0;
  response = { count: 0, next: null, previous: null, results: [] };

  await appointmentsApi.list({
    date: '2026-12-05',
    doctor_id: 'doctor-001',
    status: 'confirmed',
    followup_status: 'needs_follow_up',
    page: 2,
    page_size: 20,
  });

  assert.equal(
    calls[0].path,
    'api/v1/appointments/?date=2026-12-05&doctor_id=doctor-001&status=confirmed&followup_status=needs_follow_up&page=2&page_size=20',
  );
});

test('reads appointment history from the dedicated endpoint', async () => {
  calls.length = 0;
  response = [];

  await appointmentsApi.history('appointment/001');

  assert.equal(calls[0].path, 'api/v1/appointments/appointment%2F001/history/');
  assert.equal(calls[0].options, undefined);
});

test('links a temporary appointment to an existing patient with the documented payload', async () => {
  calls.length = 0;
  response = { id: 'appointment-001' };

  await appointmentsApi.linkPatient('appointment-001', {
    patient_id: 'patient-001',
    note: 'تطبیق پرونده',
  });

  assert.equal(calls[0].path, 'api/v1/appointments/appointment-001/link-patient/');
  assert.equal(calls[0].options?.method, 'POST');
  assert.equal(calls[0].options?.body, JSON.stringify({
    patient_id: 'patient-001',
    note: 'تطبیق پرونده',
  }));
});
