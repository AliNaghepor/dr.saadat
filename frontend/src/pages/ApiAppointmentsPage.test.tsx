import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { ApiError } from '../api/client';
import type { ApiAppointment } from '../api/appointments';
import type { ApiPatient } from '../api/patients';
import { jalaliDateIso } from '../utils/jalaliDateIso';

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
let lastListDoctor: string | undefined;
let createCalls: Array<Record<string, unknown>> = [];
let doctorListCalls = 0;
let cancelCalls: Array<[string, string]> = [];
let noDoctors = false;
let listRows: ApiAppointment[] = [];
let lastPatientQuery: string | undefined;
let lastPatientSize: number | undefined;
let patientSearchRows: Partial<ApiPatient>[] = [];
let updateCalls: unknown[][] = [];
let rescheduleCalls: unknown[][] = [];
let upcomingCalls: Array<[string, string]> = [];
let summaryRequests: Array<[string, string, string]> = [];
let summaryRows: {date: string; count: number}[] = [];
let calendarRequests: Array<[number, number]> = [];
let signedCalendarDays: { date: string; is_official_holiday: boolean; events: { title: string; is_official_holiday: boolean }[] }[] = [];

const appointmentsApi = {
  officialCalendarMonth: async (year: number, month: number) => {
    calendarRequests.push([year, month]);
    return year === 1405 && month === 10 && signedCalendarDays.length
      ? { package: { package_version: 'test' }, days: signedCalendarDays }
      : { package: null, days: [] };
  },
  calendarCounts: async (doctor: string, from: string, through: string) => {
    summaryRequests.push([doctor, from, through]);
    return {results: summaryRows};
  },
  list: async (params: { doctor_id?: string }) => {
    lastListDoctor = params.doctor_id;
    appointmentListCalls += 1;
    if (appointmentListError) throw appointmentListError;
    return { count: listRows.length, next: null, previous: null, results: listRows };
  },
  create: async (input: Record<string, unknown>) => {
    createCalls.push(input);
    if (createError) throw createError;
    return { id: 'appointment-created' };
  },
  upcoming: async (patientId: string, fromDate: string) => {
    upcomingCalls.push([patientId, fromDate]);
    const row = { patient_id: patientId, appointment_date: fromDate, start_time: '10:29:00', status: 'scheduled' };
    const results = [
      { ...row, id: 'same-day' },
      { ...row, id: 'later', appointment_date: '2099-12-31', start_time: '11:29:00' },
      { ...row, id: 'earlier', appointment_date: '2000-01-01', start_time: '12:29:00' },
      { ...row, id: 'cancelled', start_time: '13:29:00', status: 'cancelled' },
      { ...row, id: 'other-patient', patient_id: 'p-2', start_time: '14:29:00' },
    ];
    return { count: results.length, next: null, previous: null, results };
  },
  update: async (id: string, change: Record<string, unknown>) => {
    updateCalls.push([id, change]);
    listRows = listRows.map((row) => row.id === id ? {
      ...row, ...change,
      ...('followup_status' in change ? {followup_by_name: 'کاربر پیگیری جدید'} : {}),
    } : row);
    return listRows.find((row) => row.id === id);
  },
  cancel: async (id: string, reason: string) => {
    cancelCalls.push([id, reason]);
    listRows = listRows.filter((row) => row.id !== id);
    return { id, status: 'cancelled' };
  },
  reschedule: async (id: string, change: Record<string, unknown>) => {
    rescheduleCalls.push([id, change]);
    return {
      appointment: { id: 'appointment-1', status: 'rescheduled' },
      replacement: { id: 'appointment-2', status: 'scheduled' },
    };
  },
};

const doctorsApi = {
  list: async () => {
    doctorListCalls += 1;
    return {
      count: 1,
      next: null,
      previous: null,
      results: noDoctors ? [] : [{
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
  list: async (params: { q?: string;page_size?:number }) => { lastPatientQuery = params.q; lastPatientSize=params.page_size; return { count: patientSearchRows.length, next: null, previous: null, results: patientSearchRows }; },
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

async function chooseDoctor() {
  const filter = await screen.findByRole('combobox', { name: 'پزشک' });
  fireEvent.change(filter, { target: { value: 'doctor-1' } });
  return filter;
}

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
  cancelCalls = [];
  noDoctors = false;
  listRows = [];
  patientSearchRows = [];
  lastPatientQuery = undefined;
  lastPatientSize=undefined;
  updateCalls = [];
  rescheduleCalls = [];
  upcomingCalls = [];
  summaryRequests = [];
  summaryRows = [];
  calendarRequests = [];
  signedCalendarDays = [];
});

test('does not expose appointment creation without the create and doctor-read permissions', async () => {
  permissions = ['appointments.read'];

  render(<ApiAppointmentsPage />);

  assert.equal(appointmentListCalls, 0);
  assert.equal(doctorListCalls, 0);
  assert.equal(screen.queryByRole('button', { name: 'ثبت نوبت جدید' }), null);
  assert.match(screen.getByText(/مجوز ثبت نوبت/).textContent || '', /مجوز ثبت نوبت/);
});

test('displays the actual selected holiday without requiring a doctor or calendar permission', () => {
  render(<ApiAppointmentsPage />);
  const calendar = within(screen.getByRole('region', { name: /تقویم ماهانه/ }));
  fireEvent.change(calendar.getByRole('combobox', { name: 'سال تقویم' }), { target: { value: '1405' } });
  fireEvent.change(calendar.getByRole('combobox', { name: 'ماه تقویم' }), { target: { value: '10' } });
  fireEvent.click(calendar.getByRole('button', { name: '۱۴۰۵/۱۰/۰۲' }));
  assert.match(screen.getByText('تعطیل رسمی').parentElement?.textContent ?? '', /میلاد امام علی .*روز پدر/);
  assert.equal(calendarRequests.length, 0);
  fireEvent.click(calendar.getByRole('button', { name: '۱۴۰۵/۱۰/۰۳' }));
  assert.equal(screen.queryByText('تعطیل رسمی'), null);
});

test('prefers signed holiday occasions, hides unrelated events, and drops the title after changing month', async () => {
  permissions.push('appointments.calendar.read');
  signedCalendarDays = [{
    date: jalaliDateIso('1405/10/02'),
    is_official_holiday: true,
    events: [
      { title: 'مناسبت آزمایشی رسمی', is_official_holiday: true },
      { title: 'رویداد غیرتعطیل', is_official_holiday: false },
    ],
  }];
  render(<ApiAppointmentsPage />);
  const calendar = within(screen.getByRole('region', { name: /تقویم ماهانه/ }));
  fireEvent.change(calendar.getByRole('combobox', { name: 'سال تقویم' }), { target: { value: '1405' } });
  fireEvent.change(calendar.getByRole('combobox', { name: 'ماه تقویم' }), { target: { value: '10' } });
  const holiday = calendar.getByRole('button', { name: '۱۴۰۵/۱۰/۰۲' });
  await waitFor(() => assert.equal(holiday.getAttribute('title'), 'مناسبت آزمایشی رسمی'));
  fireEvent.click(holiday);
  assert.match(screen.getByText('تعطیل رسمی').parentElement?.textContent ?? '', /مناسبت آزمایشی رسمی/);
  assert.equal(calendar.queryByText(/رویداد غیرتعطیل/), null);
  fireEvent.click(calendar.getByRole('button', { name: 'ماه بعد' }));
  assert.equal(screen.queryByText(/مناسبت آزمایشی رسمی/), null);
});

test('submits the temporary-patient workflow and surfaces a backend 409 conflict', async () => {
  createError = new ApiError(409, { message: 'این بازه زمانی برای پزشک رزرو شده است.' }, 'conflict');

  render(<ApiAppointmentsPage />);

  await waitFor(() => assert.equal(doctorListCalls, 1));
  // The create button appears only after the async doctor response populates state.
  await waitFor(() => assert.ok(screen.getByRole('button', { name: 'ثبت نوبت جدید' })));
  fireEvent.click(screen.getByRole('button', { name: 'ثبت نوبت جدید' }));

  const doctor = screen.getByRole('heading', { name: 'ثبت نوبت جدید' }).closest('form')?.querySelector('select');
  assert.ok(doctor);
  assert.equal(doctor.value, 'doctor-1');
  const form = screen.getByRole('heading', { name: 'ثبت نوبت جدید' }).closest('form');
  assert.ok(form);
  const timeInput = form.querySelector<HTMLInputElement>('input[data-clock-24]');
  assert.ok(timeInput);
  const date = screen.getByRole('button', { name: /^تاریخ نوبت / });
  fireEvent.click(date);
  assert.ok(screen.getByRole('group', { name: 'تقویم تاریخ نوبت' }));
  fireEvent.click(screen.getAllByRole('button', { name: /^امروز$/ }).at(-1)!);
  assert.equal(date.getAttribute('aria-expanded'), 'false');
  assert.equal(timeInput.type, 'text');
  fireEvent.change(timeInput, { target: { value: '۱۴۳۰' } });
  fireEvent.change(screen.getByLabelText('نام'), { target: { value: 'علی' } });
  fireEvent.change(screen.getByLabelText('نام خانوادگی'), { target: { value: 'رضایی' } });
  fireEvent.change(screen.getByLabelText('شناسه اتباع',{exact:true}), { target: {value:'۱۲۳۴۵۶۷۸۹۱۲۳'} });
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
  assert.equal(createCalls[0].start_time, '14:30');
  assert.equal(createCalls[0].doctor_id, 'doctor-1');
  assert.equal(createCalls[0].patient_id, undefined);
  assert.deepEqual(createCalls[0].temporary_patient_info, {
    first_name: 'علی',
    last_name: 'رضایی',
    mobile: '',
    landline: '',
    alternate_identifier: '123456789123',
  });
  assert.equal(createCalls[0].duration_minutes,1);
  assert.equal(createCalls[0].reason,'');
});

test('renders a forbidden state when the appointments API denies list access', async () => {
  appointmentListError = new ApiError(403, { message: 'دسترسی مشاهده نوبت‌ها ندارید.' }, 'forbidden');

  render(<ApiAppointmentsPage />);
  await chooseDoctor();

  assert.match(
    (await screen.findByRole('alert')).textContent || '',
    /دسترسی مشاهده نوبت‌ها ندارید/,
  );
});

test('requires a cancellation reason and refreshes the schedule after submitting it', async () => {
  listRows = [{
    id: 'appointment-1',
    patient_id: null, patient: null, doctor_id: 'doctor-1', doctor: null,
    appointment_date: '2027-01-15', reason: '', rescheduled_to_id: null,
    created_by_id: 1, updated_by_id: 1, created_at: '', updated_at: '',
    appointment_number: '1',
    start_time: '09:00:00',
    duration_minutes: 15,
    temporary_patient_info: { first_name: 'مراجع', last_name: 'آزمایشی' },
    status: 'scheduled',
    followup_status: 'not_contacted',
  }];
  render(<ApiAppointmentsPage />);
  await chooseDoctor();

  fireEvent.click(await screen.findByRole('button', { name: 'لغو نوبت' }));
  const submit = screen.getByRole<HTMLButtonElement>('button', { name: 'تأیید لغو' });
  assert.equal(submit.disabled, true);
  fireEvent.change(screen.getByLabelText('علت لغو'), { target: { value: ' درخواست بیمار ' } });
  assert.equal(submit.disabled, false);
  fireEvent.click(submit);

  await waitFor(() => {
    assert.deepEqual(cancelCalls, [['appointment-1', 'درخواست بیمار']]);
    assert.equal(Boolean(screen.queryByRole('button', { name: 'لغو نوبت' })), false);
  });
});

test('explains why an empty clinic cannot create an appointment', async () => {
  noDoctors = true;
  render(<ApiAppointmentsPage />);
  await screen.findByText(/ابتدا یک پزشک فعال لازم است/);
  assert.equal(screen.queryByRole('button', { name: 'ثبت نوبت جدید' }), null);
  assert.ok(screen.getByText('برای دیدن نوبت‌های این روز، پزشک را انتخاب کنید.'));
});

test('shows the full Persian month on the page without opening a picker', async () => {
  render(<ApiAppointmentsPage />);
  const calendar = screen.getByRole('region', { name: 'تقویم ماهانهٔ نوبت‌ها' });
  assert.ok(calendar.querySelectorAll('button[aria-pressed]').length >= 35);
  const month = screen.getByRole('combobox', { name: 'ماه تقویم' }) as HTMLSelectElement;
  await chooseDoctor();
  await waitFor(() => assert.equal(appointmentListCalls, 1));
  const before = month.value;
  fireEvent.click(screen.getByRole('button', { name: 'ماه بعد' }));
  assert.notEqual(month.value, before);
  await waitFor(() => assert.ok(appointmentListCalls >= 2));
});

test('never requests all doctors; queries only the selected doctor and clears the list when deselected', async () => {
  render(<ApiAppointmentsPage />);
  const picker = await screen.findByRole('combobox', { name: 'پزشک' }) as HTMLSelectElement;
  assert.equal(picker.value, '');
  assert.ok(screen.getByRole('option', { name: 'انتخاب پزشک' }));
  assert.equal(appointmentListCalls, 0);
  await chooseDoctor();
  await waitFor(() => assert.equal(lastListDoctor, 'doctor-1'));
  fireEvent.change(picker, { target: { value: '' } });
  assert.ok(screen.getByText('برای دیدن نوبت‌های این روز، پزشک را انتخاب کنید.'));
  assert.equal(appointmentListCalls, 1);
});

test('lists real linked and temporary contacts, file number and staff; updates follow-up inline', async () => {
  permissions.push('patients.read');
  const linked: ApiAppointment = {
    id: 'linked', appointment_number: '0000000100', patient_id: 'p-1',
    patient: { file_number: '000123', full_name: 'آرمان نمونه', mobile: '09120000000', landline: '02100000000', national_id: '0012345679' },
    temporary_patient_info: {}, doctor_id: 'doctor-1', doctor: null,
    appointment_date: '2027-01-15', start_time: '10:12:00', duration_minutes: 1,
    reason: 'ویزیت', status: 'scheduled', followup_status: 'not_contacted',
    rescheduled_to_id: null, created_by_id: 1, updated_by_id: 2,
    created_by_name: 'مینا رضایی', followup_by_name: 'نگار کاظمی', created_at: '', updated_at: '',
  };
  listRows = [linked, {
    ...linked, id: 'temporary', patient_id: null, patient: null,
    temporary_patient_info: { first_name: 'بهار', last_name: 'نمونه', mobile: '09130000000', landline: '07100000000', alternate_identifier: '9000012345' },
  }];
  render(<ApiAppointmentsPage />);
  await chooseDoctor();
  assert.equal(screen.queryByRole('columnheader', { name: 'پزشک' }), null);
  const details = await screen.findByRole('button', { name: 'جزئیات نوبت: آرمان نمونه' });
  const row = within(details.closest('tr')!);
  assert.ok(row.getByText('۱۲۳'));
  assert.ok(row.getByText('۱۰:۱۲'));
  assert.ok(row.getByText('09120000000'));
  assert.ok(row.getByText('02100000000'));
  assert.ok(row.getByText('مینا رضایی'));
  assert.ok(row.getByText('۰۰۱۲۳۴۵۶۷۹'));
  assert.ok(row.getByText('نگار کاظمی'));
  assert.ok(row.getByRole('button', { name: 'لغو نوبت' }));
  assert.equal(row.queryByText('۰۰۰۰۰۰۰۱۰۰'), null);
  const temporary = within(screen.getByRole('button', { name: 'جزئیات نوبت: بهار نمونه' }).closest('tr')!);
  assert.ok(temporary.getByText('09130000000'));
  assert.ok(temporary.getByText('07100000000'));
  assert.ok(temporary.getByText('۹۰۰۰۰۱۲۳۴۵'));
  assert.equal(screen.queryByText(/بیمار دارای پرونده|مراجع موقت/), null);
  const reason = row.getByRole('textbox', { name: 'علت مراجعه: آرمان نمونه' });
  fireEvent.change(reason, { target: { value: 'ترمیم' } });
  fireEvent.blur(reason);
  fireEvent.change(row.getByRole('combobox', { name: 'وضعیت نوبت: آرمان نمونه' }), { target: { value: 'confirmed' } });
  fireEvent.change(row.getByRole('combobox', { name: 'پیگیری: آرمان نمونه' }), { target: { value: 'contacted' } });
  await waitFor(() => assert.deepEqual(updateCalls, [
    ['linked', { reason: 'ترمیم' }],
    ['linked', { status: 'confirmed' }],
    ['linked', { followup_status: 'contacted' }],
  ]));
  await waitFor(() => assert.ok(row.getByText('کاربر پیگیری جدید')));
  assert.ok(row.getByText('مینا رضایی'));
  assert.equal(row.queryByText('نگار کاظمی'), null);
});

test('chooses a real patient from search and saves initial follow-up in the same request', async () => {
  permissions.push('appointments.read', 'patients.read');
  patientSearchRows = [{ id: 'p-1', file_number: '123', first_name: 'نگار', last_name: 'نمونه', mobile: '09140000000' }];
  render(<ApiAppointmentsPage />);
  fireEvent.click(await screen.findByRole('button', { name: 'ثبت نوبت جدید' }));
  assert.equal(screen.queryByLabelText('نوع مراجعه'), null);
  fireEvent.change(screen.getByLabelText('جست‌وجوی بیمار'), { target: { value: 'نگار' } });
  fireEvent.click(await screen.findByRole('button', { name: /نگار نمونه/ }));
  assert.ok(screen.getByRole('button', { name: 'برداشتن انتخاب' }));
  assert.equal(screen.queryByLabelText('نام خانوادگی'), null);
  const upcoming = within(screen.getByRole('region', { name: 'نوبت‌های آیندهٔ بیمار' }));
  assert.ok(await upcoming.findByRole('table'));
  assert.ok(await upcoming.findByText('۱۰:۲۹'));
  assert.ok(upcoming.getByText('۱۱:۲۹'));
  assert.equal(upcoming.queryByText('۱۲:۲۹'), null);
  assert.equal(upcoming.queryByText('۱۳:۲۹'), null);
  assert.equal(upcoming.queryByText('۱۴:۲۹'), null);
  const firstDate = upcomingCalls[0][1];
  fireEvent.click(screen.getByRole('button', { name: /^تاریخ نوبت / }));
  const picker = within(screen.getByRole('group', { name: 'تقویم تاریخ نوبت' }));
  const differentDate = picker.getAllByRole('button', { pressed: false }).find((button) => /^\S+\/\S+\/\S+$/.test(button.getAttribute('aria-label') ?? ''));
  assert.ok(differentDate);
  fireEvent.click(differentDate);
  // Moving the draft date must not hide existing bookings before that date.
  assert.equal(upcomingCalls.length, 1);
  assert.equal(upcomingCalls.at(-1)?.[1], firstDate);
  assert.ok(upcoming.getByText('۱۰:۲۹'));
  assert.ok(upcoming.getByText('۱۱:۲۹'));
  fireEvent.change(screen.getByLabelText('پیگیری اولیه'), { target: { value: 'contacted' } });
  fireEvent.click(screen.getByRole('button', { name: /^ثبت نوبت$/ }));
  await waitFor(() => assert.equal(createCalls.length, 1));
  assert.equal(createCalls[0].patient_id, 'p-1');
  assert.equal(createCalls[0].temporary_patient_info, undefined);
  assert.equal(createCalls[0].followup_status, 'contacted');
});


test('search accepts a single Persian file digit and Enter does not submit the form', async () => {
  permissions.push('appointments.read', 'patients.read');
  patientSearchRows = [{ id: 'p-7', file_number: '00000007', first_name: 'بیمار', last_name: 'آزمایشی' }];
  render(<ApiAppointmentsPage />);
  fireEvent.click(await screen.findByRole('button', { name: 'ثبت نوبت جدید' }));
  const search = screen.getByRole('searchbox', { name: 'جست‌وجوی بیمار' });
  fireEvent.change(search, { target: { value: '۷' } });
  assert.equal(fireEvent.keyDown(search, { key: 'Enter' }), false);
  await screen.findByRole('button', { name: /بیمار آزمایشی/ });
  assert.equal(lastPatientQuery, '7');
  assert.equal(lastPatientSize,1);
  assert.equal(createCalls.length, 0);
});

test('missing patient details are shown in the appointment form instead of native validation', async () => {
  render(<ApiAppointmentsPage />);
  const open = await screen.findByRole('button', { name: 'ثبت نوبت جدید' });
  fireEvent.click(open);
  const form = screen.getByRole('heading', { name: 'ثبت نوبت جدید' }).closest('form');
  assert.ok(form?.noValidate);
  fireEvent.click(screen.getByRole('button', { name: /^ثبت نوبت$/ }));
  assert.match((await screen.findByRole('alert')).textContent ?? '', /نام و نام خانوادگی/);
  assert.equal(createCalls.length, 0);
});


test('24-hour clock parser accepts midnight and rejects ambiguous or invalid times', async () => {
  const { parseClockTime24 } = await import('../utils/clockTime');
  assert.equal(parseClockTime24('۰۰:۰۵'), '00:05');
  assert.equal(parseClockTime24('٢٣:٥٩'), '23:59');
  assert.equal(parseClockTime24('930'), '09:30');
  for (const invalid of ['24:00', '23:60', '١٢:٤٣ PM', '9', '09:05:00']) {
    assert.equal(parseClockTime24(invalid), null, invalid);
  }
});


test('prints only selected doctor and date with exactly five columns, never phones or staff names', async () => {
  permissions.push('appointments.print', 'patients.read');
  const { getCurrentJalaliDate, toPersianDigits } = await import('../utils/jalali');
  const { jalaliDateIso, jalaliDateLabel } = await import('../utils/jalaliDateIso');
  const appointment_date = jalaliDateIso(getCurrentJalaliDate());
  const linked: ApiAppointment = {
    id: 'printable', appointment_number: '9', patient_id: 'p-1',
    patient: { file_number: '000123', full_name: 'بیمار نمونه', mobile: '09120000000', landline: '02100000000' },
    temporary_patient_info: {}, doctor_id: 'doctor-1', doctor: null,
    appointment_date, start_time: '14:30:00', duration_minutes: 1,
    reason: 'علت نمونه', status: 'confirmed', followup_status: 'contacted',
    rescheduled_to_id: null, created_by_id: 1, updated_by_id: 2,
    created_by_name: 'اپراتور نمونه', followup_by_name: 'پیگیر نمونه', created_at: '', updated_at: '',
  };
  listRows = [linked, {...linked, id: 'other-doctor', doctor_id: 'other', reason: 'برای پزشک دیگر'}, {...linked, id: 'other-date', appointment_date: '2099-12-31', reason: 'برای روز دیگر'}];
  let selected = '';
  const captured: { sheet?: HTMLElement } = {};
  const print = mock.method(window, 'print', () => {
    const current = document.querySelector<HTMLElement>('.appointment-day-print[data-print-active="true"]');
    if (current) captured.sheet = current.cloneNode(true) as HTMLElement;
    selected = document.querySelector<HTMLSelectElement>('.studio-day select')?.selectedOptions[0].textContent ?? '';
  });
  try {
    render(<ApiAppointmentsPage />);
    const button = screen.getByRole('button', { name: 'چاپ لیست' }) as HTMLButtonElement;
    assert.equal(button.disabled, true);
    await chooseDoctor();
    await waitFor(() => assert.equal(button.disabled, false));
    fireEvent.click(button);
    assert.equal(print.mock.callCount(), 1);
    const sheet = captured.sheet;
    assert.ok(sheet);
    const columns = [...sheet.querySelectorAll('th')].map(cell => cell.textContent);
    assert.deepEqual(columns, ['ساعت', 'شماره پرونده', 'نام و نام خانوادگی', 'علت مراجعه', 'پیگیری']);
    assert.equal(sheet.querySelectorAll('tbody tr').length, 1);
    const header = sheet.querySelector('header')?.textContent ?? '';
    assert.ok(selected && header.includes(selected));
    assert.ok(header.includes(toPersianDigits(jalaliDateLabel(appointment_date))));
    assert.deepEqual([...sheet.querySelectorAll('tbody td')].map(cell => cell.textContent),
      ['۱۴:۳۰','۱۲۳','بیمار نمونه','علت نمونه','تماس گرفته شده']);
    assert.doesNotMatch(sheet.textContent ?? '', /09120000000|02100000000|اپراتور نمونه|پیگیر نمونه/);
    window.dispatchEvent(new window.Event('afterprint'));
    assert.equal(document.querySelector('[data-print-active]'), null);
  } finally {
    print.mock.restore();
  }
});

test('requests at most one calendar month for the selected doctor and exposes the count', async () => {
  permissions.push('appointments.read');
  const { getCurrentJalaliDate, toPersianDigits } = await import('../utils/jalali');
  const { jalaliDateIso, jalaliDateLabel } = await import('../utils/jalaliDateIso');
  const today = jalaliDateIso(getCurrentJalaliDate());
  summaryRows = [{date: today, count: 7}];
  render(<ApiAppointmentsPage />);
  assert.equal(summaryRequests.length, 0);
  await chooseDoctor();
  const day = screen.getByRole('button', { name: toPersianDigits(jalaliDateLabel(today)) });
  await waitFor(() => assert.equal(day.querySelector('[data-appointment-count]')?.getAttribute('data-appointment-count'), '7'));
  const [doctor, from, through] = summaryRequests[0];
  assert.equal(doctor, 'doctor-1');
  assert.match(jalaliDateLabel(from), /\/01$/);
  assert.ok(from <= today && today <= through);
  assert.ok(Date.parse(through) - Date.parse(from) <= 30 * 86400000);
  assert.equal(day.getAttribute('aria-description'), toPersianDigits(7) + ' \u0646\u0648\u0628\u062a');
  const differentDay = screen.getAllByRole('button', { pressed: false }).find(btn => /^\S+\/\S+\/\S+$/.test(btn.getAttribute('aria-label') ?? '') && !(btn as HTMLButtonElement).disabled);
  assert.ok(differentDay);
  fireEvent.click(differentDay);
  assert.equal(summaryRequests.length, 1, 'day selection must not reload the same month');
});

test('uses the single first result for national ID and shows each selected phone separately', async ()=>{
  permissions.push('appointments.read','patients.read');
  patientSearchRows=[{id:'p-1',file_number:'123',first_name:'نگار',last_name:'نمونه',national_id:'0012345679',
    mobile:'09120000000',landline:'02100000000'},{id:'p-2',first_name:'رضا',last_name:'دیگر'}];
  render(<ApiAppointmentsPage/>);
  fireEvent.click(await screen.findByRole('button',{name:'ثبت نوبت جدید'}));
  const search=screen.getByRole('searchbox',{name:'جست‌وجوی بیمار'});
  fireEvent.change(search,{target:{value:'۰۰۱۲۳۴۵۶۷۹'}});
  await screen.findByRole('button',{name:/نگار نمونه/});
  assert.equal(lastPatientQuery,'0012345679');
  assert.equal(lastPatientSize,1);
  assert.equal(screen.queryByRole('button',{name:/رضا دیگر/}),null);
  fireEvent.keyDown(search,{key:'Enter'});
  const selected=screen.getByRole('dialog',{name:'ثبت نوبت جدید'}).querySelector('.appointment-live-patient-details')!;
  assert.equal(within(selected as HTMLElement).getByText('تلفن همراه').parentElement,
    within(selected as HTMLElement).getByText('۰۹۱۲۰۰۰۰۰۰۰').closest('dd')?.parentElement);
  assert.notEqual(within(selected as HTMLElement).getByText('تلفن ثابت').parentElement,
    within(selected as HTMLElement).getByText('تلفن همراه').parentElement);
  assert.equal(createCalls.length,0);
});

test('reschedule defaults to one minute with a spinner-free numeric text field', async () => {
  listRows = [{
    id: 'appointment-1', appointment_number: '1', patient_id: null, patient: null,
    doctor_id: 'doctor-1', doctor: null, appointment_date: '2027-01-15',
    start_time: '09:00:00', duration_minutes: 30,
    temporary_patient_info: { first_name: 'مراجع', last_name: 'آزمایشی' },
    reason: '', status: 'scheduled', followup_status: 'not_contacted',
    rescheduled_to_id: null, created_by_id: 1, updated_by_id: 1, created_at: '', updated_at: '',
  }];
  render(<ApiAppointmentsPage />);
  await chooseDoctor();
  fireEvent.click(await screen.findByRole('button', { name: 'ویرایش نوبت: مراجع آزمایشی' }));
  fireEvent.click(screen.getByRole('button', { name: 'جابجایی نوبت' }));
  const duration = screen.getByRole<HTMLInputElement>('textbox', { name: /^مدت \(دقیقه\)/ });
  assert.equal(duration.value, '۱');
  assert.equal(duration.type, 'text');
  assert.equal(duration.inputMode, 'numeric');
  fireEvent.click(screen.getByRole('button', { name: 'ثبت جابجایی' }));
  await waitFor(() => assert.equal(rescheduleCalls.length, 1));
  assert.deepEqual(rescheduleCalls[0], ['appointment-1', {
    appointment_date: '2027-01-15', start_time: '09:00',
    doctor_id: 'doctor-1', duration_minutes: 1, note: '',
  }]);
});
