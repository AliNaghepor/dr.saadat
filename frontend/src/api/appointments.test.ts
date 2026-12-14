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

test('lists appointments with encoded filters and pagination', async () => {
  calls.length = 0;
  response = { count: 0, next: null, previous: null, results: [] };

  await appointmentsApi.list({
    date: '2026-12-06',
    doctor_id: 'doctor / 1',
    status: 'scheduled',
    page: 2,
    page_size: 50,
  });

  assert.equal(
    calls[0].path,
    'api/v1/appointments/?date=2026-12-06&doctor_id=doctor+%2F+1&status=scheduled&page=2&page_size=50',
  );
  assert.equal(calls[0].options, undefined);
});

test('creates an appointment for an existing patient using the strict patient_id contract', async () => {
  calls.length = 0;
  response = { id: 'appointment-1' };
  const input = {
    doctor_id: 'doctor-1',
    appointment_date: '2026-12-06',
    start_time: '09:30',
    duration_minutes: 30,
    reason: 'معاینه',
    patient_id: 'patient-1',
  };

  await appointmentsApi.create(input);

  assert.equal(calls[0].path, 'api/v1/appointments/');
  assert.equal(calls[0].options?.method, 'POST');
  assert.equal(calls[0].options?.body, JSON.stringify(input));
});

test('creates a temporary-patient appointment without sending a patient_id', async () => {
  calls.length = 0;
  response = { id: 'appointment-2' };
  const input = {
    doctor_id: 'doctor-1',
    appointment_date: '2026-12-06',
    start_time: '10:00',
    temporary_patient_info: { first_name: 'علی', last_name: 'رضایی', mobile: '09120000000' },
  };

  await appointmentsApi.create(input);

  assert.equal(calls[0].options?.method, 'POST');
  assert.equal(calls[0].options?.body, JSON.stringify(input));
  assert.equal('patient_id' in JSON.parse(String(calls[0].options?.body)), false);
});

test('updates only fields supported by the appointment PATCH contract', async () => {
  calls.length = 0;
  response = { id: 'appointment-1' };
  const input = { reason: 'درمان', status: 'confirmed' as const, followup_status: 'contacted' as const };

  await appointmentsApi.update('appointment / 1', input);

  assert.equal(calls[0].path, 'api/v1/appointments/appointment%20%2F%201/');
  assert.equal(calls[0].options?.method, 'PATCH');
  assert.equal(calls[0].options?.body, JSON.stringify(input));
});

test('preserves the bodyless cancellation request when no reason is supplied', async () => {
  calls.length = 0;
  response = { id: 'appointment-1', status: 'cancelled' };

  await appointmentsApi.cancel('appointment-1');

  assert.deepEqual(calls, [{
    path: 'api/v1/appointments/appointment-1/cancel/',
    options: { method: 'POST' },
  }]);
});

test('sends the cancellation reason with the cancellation request', async () => {
  calls.length = 0;
  response = { id: 'appointment-1', status: 'cancelled' };

  await appointmentsApi.cancel('appointment-1', 'درخواست بیمار');

  assert.deepEqual(calls, [{
    path: 'api/v1/appointments/appointment-1/cancel/',
    options: { method: 'POST', body: JSON.stringify({ reason: 'درخواست بیمار' }) },
  }]);
});

test('reschedules through the dedicated action and preserves its replacement response contract', async () => {
  calls.length = 0;
  response = {
    appointment: { id: 'appointment-1', status: 'rescheduled' },
    replacement: { id: 'appointment-2', status: 'scheduled' },
  };
  const input = {
    appointment_date: '2026-12-07',
    start_time: '11:00',
    doctor_id: 'doctor-2',
    duration_minutes: 45,
    note: 'درخواست بیمار',
  };

  const result = await appointmentsApi.reschedule('appointment-1', input);

  assert.equal(calls[0].path, 'api/v1/appointments/appointment-1/reschedule/');
  assert.equal(calls[0].options?.method, 'POST');
  assert.equal(calls[0].options?.body, JSON.stringify(input));
  assert.deepEqual(result, response);
});


test('replaces the complete weekly schedule through the schedule endpoint', async () => {
  calls.length = 0;
  response = [];
  const input = {
    days: Array.from({ length: 7 }, (_, weekday) => ({
      weekday,
      is_working: weekday < 5,
      start_time: weekday < 5 ? '09:00' : null,
      end_time: weekday < 5 ? '17:00' : null,
      break_start: null,
      break_end: null,
    })),
  };

  await appointmentsApi.replaceWeeklySchedule('doctor / 1', input);

  assert.equal(calls[0].path, 'api/v1/appointments/schedules/doctor%20%2F%201/');
  assert.equal(calls[0].options?.method, 'PUT');
  assert.equal(calls[0].options?.body, JSON.stringify(input));
});

test('saves and deletes date exceptions through the doctor-scoped endpoints', async () => {
  calls.length = 0;
  response = { id: 12 };
  const input = {
    exception_date: '2026-12-10',
    is_working: false,
    start_time: null,
    end_time: null,
    break_start: null,
    break_end: null,
    reason: 'مرخصی',
  };

  await appointmentsApi.saveScheduleException('doctor-1', input);
  await appointmentsApi.deleteScheduleException('doctor-1', 12);

  assert.deepEqual(calls, [
    {
      path: 'api/v1/appointments/schedules/doctor-1/exceptions/',
      options: { method: 'POST', body: JSON.stringify(input) },
    },
    {
      path: 'api/v1/appointments/schedules/doctor-1/exceptions/12/',
      options: { method: 'DELETE' },
    },
  ]);
});
