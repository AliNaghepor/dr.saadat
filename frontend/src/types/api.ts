export interface ApiErrorDetail { field: string | null; code: string; message: string; }
export interface ApiErrorEnvelope { error: { code: string; message: string; details: ApiErrorDetail[] }; }
export interface PaginatedResponse<T> { count: number; next: string | null; previous: string | null; results: T[]; }
export interface AuthenticatedUser {
  username: string; is_superuser: boolean; account_status: "active" | "inactive" | "locked";
  roles: string[]; permissions: string[];
}
export interface LoginResponse { user: AuthenticatedUser; csrf_token: string; }
export interface Patient {
  id: string; file_number: string; national_id: string; alternate_identifier: string;
  first_name: string; last_name: string; gender: string; birth_date: string | null; birth_date_jalali: string;
  father_name: string; address: string; landline: string; mobile: string; occupation: string; education: string;
  marital_status: string; referral_source: string; organization_id: number | null; organization_name: string | null;
  primary_doctor_id: string | null; primary_doctor: { id?: string; full_name?: string; specialty?: string } | null;
  created_at: string; updated_at: string;
}
export interface PatientCreateInput {
  national_id?: string; alternate_identifier?: string; first_name: string; last_name: string; gender?: string;
  birth_date_jalali?: string; father_name?: string; address?: string; landline?: string; mobile?: string;
  occupation?: string; education?: string; marital_status?: string; referral_source?: string;
  organization_id?: number | null; primary_doctor_id?: string | null;
}
export interface Doctor {
  id: string; first_name: string; last_name: string; license_number: string; specialty: string;
  phone: string; email: string; notes: string; is_active: boolean; created_at: string; updated_at: string;
}
export interface Appointment {
  id: string; appointment_number: string; patient_id: string | null;
  temporary_patient_info: { first_name: string; last_name: string; mobile?: string; landline?: string } | null;
  doctor_id: string; doctor: { id?: string; full_name?: string; specialty?: string } | null;
  appointment_date: string; start_time: string; duration_minutes: number; reason: string; status: string;
  followup_status: string; rescheduled_to_id: string | null; created_by_id: number; updated_by_id: number;
  created_at: string; updated_at: string;
}
export interface AppointmentCreateInput {
  patient_id?: string | null;
  temporary_patient_info?: { first_name: string; last_name: string; mobile?: string; landline?: string };
  doctor_id: string; appointment_date: string; start_time: string; duration_minutes?: number; reason?: string;
}
export interface ApiRequestOptions extends Omit<RequestInit, "body"> { body?: unknown; }
