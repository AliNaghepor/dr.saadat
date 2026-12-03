import { apiRequest } from './client';
import type { ApiPage } from './patients';

export type ApiAppointmentStatus = 'scheduled' | 'confirmed' | 'in_progress' | 'completed' | 'cancelled' | string;

export type ApiTemporaryPatientInfo = {
  first_name: string;
  last_name: string;
  mobile?: string;
};

export type ApiAppointment = {
  id: string;
  appointment_number: number;
  patient_id: string | null;
  temporary_patient_info: ApiTemporaryPatientInfo | null;
  doctor_id: string;
  doctor: { id: string; full_name: string } | null;
  appointment_date: string;
  start_time: string;
  duration_minutes: number;
  reason: string;
  status: ApiAppointmentStatus;
  followup_status: string;
  rescheduled_to_id: string | null;
  created_by_id: number;
  updated_by_id: number;
  created_at: string;
  updated_at: string;
};

export type AppointmentCreateInput = {
  patient_id?: string | null;
  temporary_patient_info?: ApiTemporaryPatientInfo;
  doctor_id: string;
  appointment_date: string;
  start_time: string;
  duration_minutes?: number;
  reason?: string;
};

export type AppointmentListQuery = {
  date?: string;
  doctor_id?: string;
  patient_id?: string;
  status?: string;
  followup_status?: string;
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
  update(appointmentId: string, input: Partial<AppointmentCreateInput>): Promise<ApiAppointment> {
    return apiRequest(`api/v1/appointments/${encodeURIComponent(appointmentId)}/`, {
      method: 'PATCH',
      body: JSON.stringify(input),
    });
  },
  cancel(appointmentId: string): Promise<ApiAppointment> {
    return apiRequest(`api/v1/appointments/${encodeURIComponent(appointmentId)}/cancel/`, { method: 'POST' });
  },
};
