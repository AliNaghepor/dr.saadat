import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';

type AppointmentFixture = {
  id: string;
  appointment_number: string;
  patient_id: string | null;
  temporary_patient_info: { first_name: string; last_name: string; mobile?: string; landline?: string };
  doctor_id: string;
  doctor: { id: string; full_name: string; specialty: string } | null;
  appointment_date: string;
  start_time: string;
  duration_minutes: number;
  reason: string;
  status: 'scheduled' | 'confirmed' | 'attended' | 'no_show' | 'cancelled' | 'rescheduled';
  followup_status: 'not_contacted' | 'contacted' | 'no_answer' | 'waiting_patient' | 'confirmed' | 'needs_follow_up';
  rescheduled_to_id: string | null;
  created_by_id: number;
  updated_by_id: number;
  created_at: string;
  updated_at: string;
};

const appointment: AppointmentFixture = {
  id: 'appointment-001',
  appointment_number: '0001',
  patient_id: null,
  temporary_patient_info: { first_name: 'مراجع', last_name: 'موقت', mobile: '09120000000' },
  doctor_id: 'doctor-001',
  doctor: { id: 'doctor-001', full_name: 'پزشک آزمایشی', specialty: 'عمومی' },
  appointment_date: '2026-12-05',
  start_time: '09:00:00',
  duration_minutes: 30,
  reason: 'معاینه',
  status: 'scheduled',
  followup_status: 'not_contacted',
  rescheduled_to_id: null,
  created_by_id: 1,
  updated_by_id: 1,
  created_at: '2026-12-05T08:00:00Z',
  updated_at: '2026-12-05T08:00:00Z',
};

const doctor = {
  id: 'doctor-001',
  first_name: 'پزشک',
  last_name: 'آزمایشی',
  specialty: 'عمومی',
  is_active: true,
};

const patient = {
  id: 'patient-001',
  file_number: 123,
  first_name: 'بیمار',
  last_name: 'آزمایشی',
};

let permissions: string[] = ['appointments.read'];
let listResult = { count: 1, next: null as string | null, previous: null as string | null, results: [appointment] };
let listCalls: Array<Record<string, unknown>> = [];
let patientListCalls: Array<Record<string, unknown>> = [];
let historyRows: Array<Record<string, unknown>> = [];
let createError: Error | null = null;
let rescheduleResult: { appointment: AppointmentFixture; replacement: AppointmentFixture } = {
  appointment: { ...appointment, status: 'rescheduled', rescheduled_to_id: 'appointment-002' },
  replacement: { ...appointment, id: 'appointment-002', appointment_number: '0002', appointment_date: '2026-12-06' },
};
let linkCalls: Array<{ id: string; payload: Record<string, unknown> }> = [];
let updateCalls: Array<{ id: string; payload: Record<string, unknown> }> = [];
let cancelCalls: string[] = [];
let rescheduleCalls: Array<{ id: string; payload: Record<string, unknown> }> = [];

class FakeApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

const appointmentsApi = {
  list: async (params: Record<string, unknown>) => {
    listCalls.push(params);
    return listResult;
  },
  create: async () => {
    if (createError) throw createError;
    return appointment;
  },
  update: async (id: string, payload: Record<string, unknown>) => {
    updateCalls.push({ id, payload });
    return appointment;
  },
  cancel: async (id: string) => {
    cancelCalls.push(id);
    return appointment;
  },
  reschedule: async (id: string, payload: Record<string, unknown>) => {
    rescheduleCalls.push({ id, payload });
    return rescheduleResult;
  },
  history: async () => historyRows,
  linkPatient: async (id: string, payload: Record<string, unknown>) => {
    linkCalls.push({ id, payload });
    return { ...appointment, patient_id: String(payload.patient_id), temporary_patient_info: {} };
  },
};
const doctorsApi = {
  list: async () => ({ count: 1, next: null, previous: null, results: [doctor] }),
};
const patientsApi = {
  list: async (params: Record<string, unknown>) => {
    patientListCalls.push(params);
    return { count: 1, next: null, previous: null, results: [patient] };
  },
};

mock.module('../api/appointments', { namedExports: { appointmentsApi } });
mock.module('../api/doctors', { namedExports: { doctorsApi } });
mock.module('../api/patients', { namedExports: { patientsApi } });
mock.module('../api/client', { namedExports: { ApiError: FakeApiError } });
mock.module('../context/ClinicContext', {
  namedExports: { useClinic: () => ({ currentUser: { apiPermissionCodes: permissions } }) },
});

const { ApiAppointmentsPage } = await import('./ApiAppointmentsPage');

afterEach(() => {
  cleanup();
  permissions = ['appointments.read'];
  listResult = { count: 1, next: null, previous: null, results: [appointment] };
  listCalls = [];
  patientListCalls = [];
  historyRows = [];
  createError = null;
  linkCalls = [];
  updateCalls = [];
  cancelCalls = [];
  rescheduleCalls = [];
  rescheduleResult = {
    appointment: { ...appointment, status: 'rescheduled', rescheduled_to_id: 'appointment-002' },
    replacement: { ...appointment, id: 'appointment-002', appointment_number: '0002', appointment_date: '2026-12-06' },
  };
});

test('blocks appointment data when appointments.read is missing', () => {
  permissions = ['appointments.create'];

  render(<ApiAppointmentsPage />);

  assert.match(screen.getByRole('alert').textContent || '', /appointments\.read/);
  assert.equal(listCalls.length, 0);
});

test('uses server-side filters and paginates without loading every page into memory', async () => {
  permissions = ['appointments.read', 'doctors.read'];
  listResult = { count: 21, next: 'https://api.example.test?page=2', previous: null, results: [appointment] };

  render(<ApiAppointmentsPage />);

  await screen.findByText('مراجع موقت');
  await waitFor(() => assert.equal(listCalls.length, 1));
  assert.equal(listCalls[0].page, 1);
  assert.equal(listCalls[0].page_size, 20);

  fireEvent.change(screen.getByLabelText('فیلتر وضعیت نوبت'), { target: { value: 'confirmed' } });
  await waitFor(() => assert.equal(listCalls.length, 2));
  assert.equal(listCalls[1].status, 'confirmed');
  assert.equal(listCalls[1].page, 1);

  fireEvent.click(screen.getByRole('button', { name: 'بعدی' }));
  await waitFor(() => assert.equal(listCalls.length, 3));
  assert.equal(listCalls[2].page, 2);
});

test('loads and displays appointment history through its read endpoint', async () => {
  historyRows = [{
    id: 'history-001',
    change_type: 'appointment.created',
    old_value: null,
    new_value: {},
    changed_by_id: 7,
    changed_at: '2026-12-05T08:00:00Z',
    note: 'ثبت اولیه',
    temporary_patient_snapshot: {},
  }];

  render(<ApiAppointmentsPage />);

  fireEvent.click(await screen.findByRole('button', { name: 'تاریخچه' }));

  assert.ok(await screen.findByText('appointment.created'));
  assert.ok(screen.getByText('ثبت اولیه'));
});

test('links a temporary appointment to a patient only after an explicit search and selection', async () => {
  permissions = ['appointments.read', 'appointments.patient.link', 'patients.read'];

  render(<ApiAppointmentsPage />);

  fireEvent.click(await screen.findByRole('button', { name: 'اتصال به پرونده' }));
  fireEvent.change(screen.getByPlaceholderText('نام یا شماره پرونده'), { target: { value: 'بیمار' } });
  fireEvent.click(screen.getByRole('button', { name: 'جست‌وجو' }));

  await screen.findByRole('option', { name: /123 — بیمار آزمایشی/ });
  fireEvent.change(screen.getByLabelText('پرونده بیمار'), { target: { value: 'patient-001' } });
  fireEvent.click(screen.getByRole('button', { name: 'اتصال پرونده' }));

  await waitFor(() => assert.equal(linkCalls.length, 1));
  assert.deepEqual(linkCalls[0], {
    id: 'appointment-001',
    payload: { patient_id: 'patient-001', note: '' },
  });
});

test('sends only allowed appointment status and follow-up changes', async () => {
  permissions = ['appointments.read', 'appointments.update'];

  render(<ApiAppointmentsPage />);

  fireEvent.click(await screen.findByRole('button', { name: 'ویرایش' }));
  fireEvent.change(screen.getByLabelText('وضعیت'), { target: { value: 'confirmed' } });
  fireEvent.click(screen.getByRole('button', { name: 'ذخیره تغییرات' }));

  await waitFor(() => assert.equal(updateCalls.length, 1));
  assert.equal(updateCalls[0].id, 'appointment-001');
  assert.equal(updateCalls[0].payload.status, 'confirmed');
  assert.equal(updateCalls[0].payload.followup_status, 'not_contacted');
});

test('cancels an appointment through the dedicated endpoint', async () => {
  permissions = ['appointments.read', 'appointments.cancel'];
  const originalConfirm = window.confirm;
  window.confirm = () => true;
  try {
    render(<ApiAppointmentsPage />);
    fireEvent.click(await screen.findByRole('button', { name: 'لغو' }));
    await waitFor(() => assert.deepEqual(cancelCalls, ['appointment-001']));
  } finally {
    window.confirm = originalConfirm;
  }
});

test('keeps the reschedule result and navigates to the replacement appointment date', async () => {
  permissions = ['appointments.read', 'appointments.reschedule', 'doctors.read'];

  render(<ApiAppointmentsPage />);

  fireEvent.click(await screen.findByRole('button', { name: 'جابجایی' }));
  fireEvent.change(screen.getByLabelText('تاریخ جدید'), { target: { value: '2026-12-06' } });
  fireEvent.click(screen.getByRole('button', { name: 'ثبت جابجایی' }));

  await waitFor(() => assert.equal(rescheduleCalls.length, 1));
  assert.equal(rescheduleCalls[0].id, 'appointment-001');
  assert.equal(rescheduleCalls[0].payload.appointment_date, '2026-12-06');
  assert.equal(rescheduleCalls[0].payload.start_time, '09:00');
  assert.equal(rescheduleCalls[0].payload.duration_minutes, 30);
  assert.match((await screen.findByRole('status')).textContent || '', /نوبت جدید با شماره 0002 ثبت شد/);
  await waitFor(() => assert.equal(listCalls.at(-1)?.date, '2026-12-06'));
});

test('preserves the create form and displays a 409 conflict without a duplicate submission', async () => {
  permissions = ['appointments.read', 'appointments.create', 'doctors.read'];
  createError = new FakeApiError(409, 'زمان انتخاب‌شده با نوبت دیگری تداخل دارد.');

  render(<ApiAppointmentsPage />);

  fireEvent.click(await screen.findByRole('button', { name: 'ثبت نوبت جدید' }));
  const createForm = screen.getByRole('heading', { name: 'ثبت نوبت جدید' }).closest('form');
  assert.ok(createForm);
  fireEvent.change(within(createForm as HTMLFormElement).getByLabelText('پزشک'), { target: { value: 'doctor-001' } });
  fireEvent.change(screen.getByLabelText('نام'), { target: { value: 'کاربر' } });
  fireEvent.change(screen.getByLabelText('نام خانوادگی'), { target: { value: 'آزمایشی' } });
  fireEvent.click(screen.getByRole('button', { name: 'ثبت نوبت' }));

  assert.ok(await screen.findByText('زمان انتخاب‌شده با نوبت دیگری تداخل دارد.'));
  assert.equal((screen.getByLabelText('نام') as HTMLInputElement).value, 'کاربر');
  assert.equal((screen.getByLabelText('نام خانوادگی') as HTMLInputElement).value, 'آزمایشی');
});
