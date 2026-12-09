import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { ApiError } from '../api/client';

let permissions: string[] = [
  'appointments.create',
  'appointments.update',
  'appointments.cancel',
  'appointments.reschedule',
  'doctors.read',
];
let appointmentListError: Error | null = null;
let createError: Error | null = null;
let appointmentListCalls = 0;
let createCalls: Array<Record<string, unknown>> = [];
let doctorListCalls = 0;
let appointments: Record<string, unknown>[] = [];
let cancelCalls: Array<[string, string]> = [];

const appointmentsApi = {
  list: async () => {
    appointmentListCalls += 1;
    if (appointmentListError) throw appointmentListError;
    return { count: appointments.length, next: null, previous: null, results: appointments };
  },
  create: async (input: Record<string, unknown>) => {
    createCalls.push(input);
    if (createError) throw createError;
    return { id: 'appointment-created' };
  },
  update: async () => ({ id: 'appointment-1' }),
  cancel: async (id: string, reason: string) => {
    cancelCalls.push([id, reason]);
    appointments = [];
    return { id, status: 'cancelled' };
  },
  reschedule: async () => ({
    appointment: { id: 'appointment-1', status: 'rescheduled' },
    replacement: { id: 'appointment-2', status: 'scheduled' },
  }),
};

const doctorsApi = {
  list: async () => {
    doctorListCalls += 1;
    return {
      count: 1,
      next: null,
      previous: null,
      results: [{
        id: 'doctor-1',
        first_name: 'دکتر',
        last_name: 'آزمایشی',
        specialty: 'عمومی',
        is_active: true,
      }],
    };
  },
};

const patientsApi = {
  list: async () => ({ count: 0, next: null, previous: null, results: [] }),
};

mock.module('../api/appointments', { namedExports: { appointmentsApi } });
mock.module('../api/doctors', { namedExports: { doctorsApi } });
mock.module('../api/patients', { namedExports: { patientsApi } });
mock.module('../context/ClinicContext', {
  namedExports: {
    useClinic: () => ({ currentUser: { apiPermissionCodes: permissions } }),
  },
});

const { ApiAppointmentsPage } = await import('./ApiAppointmentsPage');

afterEach(() => {
  cleanup();
  permissions = [
    'appointments.create',
    'appointments.update',
    'appointments.cancel',
    'appointments.reschedule',
    'doctors.read',
  ];
  appointmentListError = null;
  createError = null;
  appointmentListCalls = 0;
  createCalls = [];
  doctorListCalls = 0;
  appointments = [];
  cancelCalls = [];
});

test('does not expose appointment creation without the create and doctor-read permissions', async () => {
  permissions = ['appointments.read'];

  render(<ApiAppointmentsPage />);

  await waitFor(() => assert.equal(appointmentListCalls, 1));
  assert.equal(doctorListCalls, 0);
  assert.equal(screen.queryByRole('button', { name: 'ثبت نوبت جدید' }), null);
  assert.match(screen.getByText(/مجوز ثبت نوبت/).textContent || '', /مجوز ثبت نوبت/);
});

test('submits the temporary-patient workflow and surfaces a backend 409 conflict', async () => {
  createError = new ApiError(409, { message: 'این بازه زمانی برای پزشک رزرو شده است.' }, 'conflict');

  render(<ApiAppointmentsPage />);

  await waitFor(() => assert.equal(appointmentListCalls, 1));
  await waitFor(() => assert.equal(doctorListCalls, 1));
  // The create button appears only after the async doctor response populates state.
  await waitFor(() => assert.ok(screen.getByRole('button', { name: 'ثبت نوبت جدید' })));
  fireEvent.click(screen.getByRole('button', { name: 'ثبت نوبت جدید' }));
  await screen.findByRole('option', { name: /دکتر آزمایشی/ });

  fireEvent.change(screen.getByLabelText('پزشک'), { target: { value: 'doctor-1' } });
  const form = screen.getByRole('heading', { name: 'ثبت نوبت جدید' }).closest('form');
  assert.ok(form);
  const dateInput = form.querySelector('input[type="date"]');
  const timeInput = form.querySelector('input[type="time"]');
  assert.ok(dateInput);
  assert.ok(timeInput);
  fireEvent.change(dateInput, { target: { value: '2026-12-07' } });
  fireEvent.change(timeInput, { target: { value: '09:00' } });
  fireEvent.change(screen.getByLabelText('نام'), { target: { value: 'علی' } });
  fireEvent.change(screen.getByLabelText('نام خانوادگی'), { target: { value: 'رضایی' } });
  assert.equal(
    form.checkValidity(),
    true,
    Array.from(form.elements)
      .filter((element) => element.matches('input, select, textarea'))
      .map((element) => element as HTMLInputElement)
      .filter((element) => !element.checkValidity())
      .map((element) => `${element.tagName.toLowerCase()}[${element.getAttribute('aria-label') || element.getAttribute('name') || element.type || 'select'}]=${element.value}`)
      .join(', '),
  );

  // Use the real submit control after proving that browser constraint validation passes.
  fireEvent.click(screen.getByRole('button', { name: /^ثبت نوبت$/ }));

  await waitFor(() => {
    const actionAlert = screen.queryByRole('alert');
    assert.ok(
      createCalls.length === 1 || actionAlert,
      'Submitting the appointment neither called the API nor rendered an action error.',
    );
  });
  assert.equal(
    createCalls.length,
    1,
    `Appointment API was not called. UI action error: ${screen.queryByRole('alert')?.textContent || 'none'}`,
  );
  await waitFor(() => assert.ok(screen.getByText(/این بازه زمانی برای پزشک رزرو شده است/)));
  assert.equal(createCalls.length, 1);
  assert.equal(createCalls[0].doctor_id, 'doctor-1');
  assert.equal(createCalls[0].patient_id, undefined);
  assert.deepEqual(createCalls[0].temporary_patient_info, {
    first_name: 'علی',
    last_name: 'رضایی',
    mobile: '',
    landline: '',
  });
});

test('renders a forbidden state when the appointments API denies list access', async () => {
  appointmentListError = new ApiError(403, { message: 'دسترسی مشاهده نوبت‌ها ندارید.' }, 'forbidden');

  render(<ApiAppointmentsPage />);

  assert.match(
    (await screen.findByRole('alert')).textContent || '',
    /دسترسی مشاهده نوبت‌ها ندارید/,
  );
});

test('requires a cancellation reason and refreshes the schedule after submitting it', async () => {
  appointments = [{
    id: 'appointment-1',
    appointment_number: '1',
    start_time: '09:00:00',
    duration_minutes: 15,
    temporary_patient_info: { first_name: 'مراجع', last_name: 'آزمایشی' },
    status: 'scheduled',
    followup_status: 'not_contacted',
  }];
  render(<ApiAppointmentsPage />);

  fireEvent.click(await screen.findByRole('button', { name: 'لغو' }));
  const submit = screen.getByRole<HTMLButtonElement>('button', { name: 'تأیید لغو' });
  assert.equal(submit.disabled, true);
  fireEvent.change(screen.getByLabelText('علت لغو'), { target: { value: ' درخواست بیمار ' } });
  assert.equal(submit.disabled, false);
  fireEvent.click(submit);

  await waitFor(() => {
    assert.deepEqual(cancelCalls, [['appointment-1', 'درخواست بیمار']]);
    assert.equal(Boolean(screen.queryByRole('button', { name: 'لغو' })), false);
  });
});
