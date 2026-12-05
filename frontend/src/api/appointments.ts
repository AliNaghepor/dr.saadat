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
};

export type ApiAppointment = {
  id: string;
  /** The backend serializes this zero-padded sequence as a string. */
  appointment_number: string;
  patient_id: string | null;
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

export type ApiAppointmentHistory = {
  id: string;
  change_type: string;
  old_value: unknown;
  new_value: unknown;
  changed_by_id: number | null;
  changed_at: string;
  note: string;
  temporary_patient_snapshot: ApiTemporaryPatientInfo | Record<string, never>;
};

export type AppointmentPatientLinkInput = {
  patient_id: string;
  note?: string;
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

function queryString(query: AppointmentListQuery): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== '') params.set(key, String(value));
  }
  const value = params.toString();
  return value ? `?${value}` : '';
}

export const appointmentsApi = {
  list(query: AppointmentListQuery = {}): Promise<ApiPage<ApiAppointment>> {
    return apiRequest(`api/v1/appointments/${queryString(query)}`);
  },
  get(appointmentId: string): Promise<ApiAppointment> {
    return apiRequest(`api/v1/appointments/${encodeURIComponent(appointmentId)}/`);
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
  cancel(appointmentId: string): Promise<ApiAppointment> {
    return apiRequest(`api/v1/appointments/${encodeURIComponent(appointmentId)}/cancel/`, { method: 'POST' });
  },
  reschedule(appointmentId: string, input: AppointmentRescheduleInput): Promise<AppointmentRescheduleResult> {
    return apiRequest(`api/v1/appointments/${encodeURIComponent(appointmentId)}/reschedule/`, {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },
  history(appointmentId: string): Promise<ApiAppointmentHistory[]> {
    return apiRequest(`api/v1/appointments/${encodeURIComponent(appointmentId)}/history/`);
  },
  linkPatient(appointmentId: string, input: AppointmentPatientLinkInput): Promise<ApiAppointment> {
    return apiRequest(`api/v1/appointments/${encodeURIComponent(appointmentId)}/link-patient/`, {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },
};
