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

export type ApiDoctorWeeklyDay = {
  weekday: number;
  is_working: boolean;
  start_time: string | null;
  end_time: string | null;
  break_start: string | null;
  break_end: string | null;
  updated_by_id?: number;
  updated_at?: string;
};

export type ApiDoctorScheduleException = {
  id: number;
  doctor_id: string;
  exception_date: string;
  is_working: boolean;
  start_time: string | null;
  end_time: string | null;
  break_start: string | null;
  break_end: string | null;
  reason: string;
  created_by_id?: number;
  updated_by_id?: number;
  created_at?: string;
  updated_at?: string;
};

export type DoctorScheduleIntervalInput = {
  is_working: boolean;
  start_time: string | null;
  end_time: string | null;
  break_start: string | null;
  break_end: string | null;
};

export type DoctorWeeklyScheduleReplaceInput = {
  days: Array<DoctorScheduleIntervalInput & { weekday: number }>;
};

export type DoctorScheduleExceptionInput = DoctorScheduleIntervalInput & {
  exception_date: string;
  reason?: string;
};

export type ApiAppointmentSchedulingPolicy = {
  allow_outside_working_hours: boolean;
  allow_on_non_working_days: boolean;
  default_duration_minutes: number;
  updated_by_id: number | null;
  updated_at: string | null;
};

export type AppointmentSchedulingPolicyInput = Partial<Pick<
  ApiAppointmentSchedulingPolicy,
  'allow_outside_working_hours' | 'allow_on_non_working_days' | 'default_duration_minutes'
>>;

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
  cancel(appointmentId: string, reason?: string): Promise<ApiAppointment> {
    return apiRequest(`api/v1/appointments/${encodeURIComponent(appointmentId)}/cancel/`, {
      method: 'POST',
      ...(reason === undefined ? {} : { body: JSON.stringify({ reason }) }),
    });
  },
  getWeeklySchedule(doctorId: string): Promise<ApiDoctorWeeklyDay[]> {
    return apiRequest(`api/v1/appointments/schedules/${encodeURIComponent(doctorId)}/`);
  },
  replaceWeeklySchedule(
    doctorId: string,
    input: DoctorWeeklyScheduleReplaceInput,
  ): Promise<ApiDoctorWeeklyDay[]> {
    return apiRequest(`api/v1/appointments/schedules/${encodeURIComponent(doctorId)}/`, {
      method: 'PUT',
      body: JSON.stringify(input),
    });
  },
  listScheduleExceptions(doctorId: string): Promise<ApiDoctorScheduleException[]> {
    return apiRequest(`api/v1/appointments/schedules/${encodeURIComponent(doctorId)}/exceptions/`);
  },
  saveScheduleException(
    doctorId: string,
    input: DoctorScheduleExceptionInput,
  ): Promise<ApiDoctorScheduleException> {
    return apiRequest(`api/v1/appointments/schedules/${encodeURIComponent(doctorId)}/exceptions/`, {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },
  deleteScheduleException(doctorId: string, exceptionId: number): Promise<void> {
    return apiRequest(
      `api/v1/appointments/schedules/${encodeURIComponent(doctorId)}/exceptions/${exceptionId}/`,
      { method: 'DELETE' },
    );
  },
  getSchedulingPolicy(): Promise<ApiAppointmentSchedulingPolicy> {
    return apiRequest('api/v1/appointments/scheduling-policy/');
  },
  updateSchedulingPolicy(input: AppointmentSchedulingPolicyInput): Promise<ApiAppointmentSchedulingPolicy> {
    return apiRequest('api/v1/appointments/scheduling-policy/', {
      method: 'PATCH',
      body: JSON.stringify(input),
    });
  },
  reschedule(appointmentId: string, input: AppointmentRescheduleInput): Promise<AppointmentRescheduleResult> {
    return apiRequest(`api/v1/appointments/${encodeURIComponent(appointmentId)}/reschedule/`, {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },
};
