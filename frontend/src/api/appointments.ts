import { apiRequest } from './client';
import type { ApiPage } from './patients';

export type ApiAppointmentStatus =
  | 'scheduled'
  | 'confirmed'
  | 'attended'
  | 'no_show'
  | 'cancelled'
  | 'rescheduled';

export type ApiAppointmentFollowupStatus =
  | 'not_contacted'
  | 'contacted'
  | 'no_answer'
  | 'waiting_patient'
  | 'confirmed'
  | 'needs_follow_up';

export type ApiTemporaryPatientInfo = {
  first_name: string;
  last_name: string;
  mobile?: string;
  landline?: string;
  national_id?: string;
  alternate_identifier?: string;
};

export type ApiAppointment = {
  id: string;
  /** The backend serializes this zero-padded sequence as a string. */
  appointment_number: string;
  patient_id: string | null;
  patient?: { file_number: string; full_name: string; mobile: string; landline: string; national_id?: string; alternate_identifier?: string } | null;
  /** Empty object is returned after a temporary patient is linked. */
  temporary_patient_info: ApiTemporaryPatientInfo | Record<string, never>;
  doctor_id: string;
  doctor: { id: string; full_name: string; specialty: string } | null;
  /** ISO-8601 Gregorian date (YYYY-MM-DD), not a Jalali date. */
  appointment_date: string;
  start_time: string;
  duration_minutes: number;
  reason: string;
  status: ApiAppointmentStatus;
  followup_status: ApiAppointmentFollowupStatus;
  rescheduled_to_id: string | null;
  created_by_id: number;
  created_by_name?: string | null;
  followup_by_name?: string | null;
  updated_by_id: number;
  created_at: string;
  updated_at: string;
};

type AppointmentCreateBase = {
  doctor_id: string;
  appointment_date: string;
  start_time: string;
  duration_minutes?: number;
  reason?: string;
  followup_status?: ApiAppointmentFollowupStatus;
};

/** The strict backend serializer requires exactly one patient source. */
export type AppointmentCreateInput = AppointmentCreateBase & (
  | { patient_id: string; temporary_patient_info?: never }
  | { patient_id?: null; temporary_patient_info: ApiTemporaryPatientInfo }
);

/** PATCH supports status/reason/follow-up only; schedule changes use reschedule/. */
export type AppointmentUpdateInput = {
  reason?: string;
  status?: ApiAppointmentStatus;
  followup_status?: ApiAppointmentFollowupStatus;
  followup_note?: string;
};

export type AppointmentRescheduleInput = {
  appointment_date: string;
  start_time: string;
  doctor_id?: string;
  duration_minutes?: number;
  reason?: string;
  note?: string;
};

export type AppointmentRescheduleResult = {
  appointment: ApiAppointment;
  replacement: ApiAppointment;
};

export type AppointmentListQuery = {
  date?: string;
  doctor_id?: string;
  patient_id?: string;
  status?: ApiAppointmentStatus;
  followup_status?: ApiAppointmentFollowupStatus;
  page?: number;
  page_size?: number;
};

function queryString(query: AppointmentListQuery | { from_date: string; page: number; page_size: number }): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== '') params.set(key, String(value));
  }
  const value = params.toString();
  return value ? `?${value}` : '';
}

export const appointmentsApi = {
  officialCalendarMonth(year: number, month: number): Promise<{
    package: { package_version: string } | null;
    days: { date: string; is_official_holiday: boolean; events: { title: string; is_official_holiday: boolean }[] }[];
  }> {
    const params = new URLSearchParams({ year: String(year), month: String(month) });
    return apiRequest('api/v1/appointments/calendar/month/?' + params);
  },
  calendarCounts(doctorId: string, fromDate: string, throughDate: string): Promise<{ results: { date: string; count: number }[] }> {
    const params = new URLSearchParams({ doctor_id: doctorId, from_date: fromDate, through_date: throughDate });
    return apiRequest('api/v1/appointments/calendar-counts/?' + params);
  },
  list(query: AppointmentListQuery = {}): Promise<ApiPage<ApiAppointment>> {
    return apiRequest(`api/v1/appointments/${queryString(query)}`);
  },
  get(appointmentId: string): Promise<ApiAppointment> {
    return apiRequest(`api/v1/appointments/${encodeURIComponent(appointmentId)}/`);
  },
  upcoming(patientId: string, fromDate: string, page = 1): Promise<ApiPage<ApiAppointment>> {
    return apiRequest(`api/v1/appointments/patients/${encodeURIComponent(patientId)}/upcoming/${queryString({ from_date: fromDate, page, page_size: 50 })}`);
  },
  create(input: AppointmentCreateInput): Promise<ApiAppointment> {
    return apiRequest('api/v1/appointments/', { method: 'POST', body: JSON.stringify(input) });
  },
  update(appointmentId: string, input: AppointmentUpdateInput): Promise<ApiAppointment> {
    return apiRequest(`api/v1/appointments/${encodeURIComponent(appointmentId)}/`, {
      method: 'PATCH',
      body: JSON.stringify(input),
    });
  },
  cancel(appointmentId: string, reason?: string): Promise<ApiAppointment> {
    return apiRequest(`api/v1/appointments/${encodeURIComponent(appointmentId)}/cancel/`, {
      method: 'POST',
      ...(reason === undefined ? {} : { body: JSON.stringify({ reason }) }),
    });
  },
  reschedule(appointmentId: string, input: AppointmentRescheduleInput): Promise<AppointmentRescheduleResult> {
    return apiRequest(`api/v1/appointments/${encodeURIComponent(appointmentId)}/reschedule/`, {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },
};
