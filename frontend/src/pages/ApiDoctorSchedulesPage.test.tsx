import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';

let permissions = ['appointments.schedule.read', 'appointments.schedule.manage', 'doctors.read'];
let weeklyDays: Array<Record<string, unknown>> = [];
let weeklySaveCalls: Array<Record<string, unknown>> = [];
let exceptionSaveCalls: Array<Record<string, unknown>> = [];
let exceptionDeleteCalls: number[] = [];
let scheduleExceptions: Array<Record<string, unknown>> = [];

const appointmentsApi = {
  getWeeklySchedule: async () => weeklyDays,
  replaceWeeklySchedule: async (_doctorId: string, input: Record<string, unknown>) => {
    weeklySaveCalls.push(input);
    weeklyDays = input.days as Array<Record<string, unknown>>;
    return weeklyDays;
  },
  listScheduleExceptions: async () => scheduleExceptions,
  saveScheduleException: async (_doctorId: string, input: Record<string, unknown>) => {
    exceptionSaveCalls.push(input);
    return { id: 8, doctor_id: 'doctor-1', ...input };
  },
  deleteScheduleException: async (_doctorId: string, id: number) => {
    exceptionDeleteCalls.push(id);
  },
};

const doctorsApi = {
  list: async () => ({
    count: 1,
    next: null,
    previous: null,
    results: [{ id: 'doctor-1', first_name: 'دکتر', last_name: 'آزمایشی', specialty: 'عمومی', is_active: true }],
  }),
};

mock.module('../api/appointments', { namedExports: { appointmentsApi } });
mock.module('../api/doctors', { namedExports: { doctorsApi } });
mock.module('../context/ClinicContext', {
  namedExports: { useClinic: () => ({ currentUser: { apiPermissionCodes: permissions } }) },
});

const { ApiDoctorSchedulesPage } = await import('./ApiDoctorSchedulesPage');

afterEach(() => {
  cleanup();
  permissions = ['appointments.schedule.read', 'appointments.schedule.manage', 'doctors.read'];
  weeklyDays = [];
  weeklySaveCalls = [];
  exceptionSaveCalls = [];
  exceptionDeleteCalls = [];
  scheduleExceptions = [];
});

test('loads the selected doctor and exposes all seven weekdays without inventing a saved schedule', async () => {
  render(<ApiDoctorSchedulesPage />);
  await screen.findByText('برای این پزشک هنوز برنامه هفتگی ثبت نشده است.');
  assert.equal(screen.getAllByRole('checkbox').length, 8);
  assert.equal(weeklySaveCalls.length, 0);
});

test('validates the working interval before sending the weekly replacement', async () => {
  render(<ApiDoctorSchedulesPage />);
  await screen.findByText('برای این پزشک هنوز برنامه هفتگی ثبت نشده است.');
  fireEvent.click(screen.getByRole('checkbox', { name: 'فعال بودن دوشنبه' }));
  fireEvent.click(screen.getByRole('button', { name: 'ذخیره برنامه هفتگی' }));
  assert.match((await screen.findByRole('alert')).textContent || '', /ساعت شروع باید قبل از ساعت پایان/);
  assert.equal(weeklySaveCalls.length, 0);
});

test('saves exactly seven weekday entries after the user supplies a valid interval', async () => {
  render(<ApiDoctorSchedulesPage />);
  await screen.findByText('برای این پزشک هنوز برنامه هفتگی ثبت نشده است.');
  fireEvent.click(screen.getByRole('checkbox', { name: 'فعال بودن دوشنبه' }));
  fireEvent.change(screen.getByLabelText('دوشنبه start_time'), { target: { value: '09:00' } });
  fireEvent.change(screen.getByLabelText('دوشنبه end_time'), { target: { value: '17:00' } });
  fireEvent.click(screen.getByRole('button', { name: 'ذخیره برنامه هفتگی' }));
  await screen.findByText('برنامه هفتگی پزشک ذخیره شد.');
  assert.equal(weeklySaveCalls.length, 1);
  const payload = weeklySaveCalls[0].days as Array<Record<string, unknown>>;
  assert.equal(payload.length, 7);
  assert.deepEqual(payload[0], {
    weekday: 0,
    is_working: true,
    start_time: '09:00',
    end_time: '17:00',
    break_start: null,
    break_end: null,
  });
});

test('prevents a date exception with a break outside the replacement working interval', async () => {
  render(<ApiDoctorSchedulesPage />);
  await screen.findByText('برای این پزشک هنوز برنامه هفتگی ثبت نشده است.');
  fireEvent.change(screen.getByLabelText('تاریخ استثنا'), { target: { value: '2026-12-10' } });
  fireEvent.click(screen.getByLabelText('این روز کاری است (با ساعت متفاوت)'));
  fireEvent.change(screen.getByLabelText('شروع ساعت استثنا'), { target: { value: '09:00' } });
  fireEvent.change(screen.getByLabelText('پایان ساعت استثنا'), { target: { value: '17:00' } });
  fireEvent.change(screen.getByLabelText('شروع استراحت استثنا'), { target: { value: '18:00' } });
  fireEvent.change(screen.getByLabelText('پایان استراحت استثنا'), { target: { value: '18:30' } });
  fireEvent.click(screen.getByRole('button', { name: 'ذخیره استثنای تاریخ' }));
  assert.match((await screen.findByRole('alert')).textContent || '', /استراحت باید کاملاً داخل ساعات کاری/);
  assert.equal(exceptionSaveCalls.length, 0);
});

test('hides mutations for a read-only schedule user', async () => {
  permissions = ['appointments.schedule.read', 'doctors.read'];
  render(<ApiDoctorSchedulesPage />);
  await screen.findByText('برای این پزشک هنوز برنامه هفتگی ثبت نشده است.');
  assert.equal(screen.queryByRole('button', { name: 'ذخیره برنامه هفتگی' }), null);
  assert.equal(screen.queryByRole('button', { name: 'ذخیره استثنای تاریخ' }), null);
  assert.ok(screen.getByText(/فقط مجوز مشاهده دارد/));
});
