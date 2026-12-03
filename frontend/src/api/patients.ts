import { apiRequest } from './client';

export type ApiPage<T> = {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
};

export type ApiDoctorSummary = {
  id: string;
  full_name: string;
};

export type ApiPatient = {
  id: string;
  file_number: number;
  national_id: string;
  alternate_identifier: string;
  first_name: string;
  last_name: string;
  gender: 'male' | 'female' | 'unspecified' | string;
  birth_date: string | null;
  birth_date_jalali: string;
  father_name: string;
  address: string;
  landline: string;
  mobile: string;
  occupation: string;
  education: string;
  marital_status: string;
  referral_source: string;
  organization_id: number | null;
  organization_name: string | null;
  primary_doctor_id: string | null;
  primary_doctor: ApiDoctorSummary | null;
  created_at: string;
  updated_at: string;
};


export type ApiPatientMedical = {
  has_opg: boolean;
  allergies: Array<{ id: number; substance: string; reaction: string; severity: string; notes: string; created_at: string }>;
  conditions: Array<{ id: number; name: string; description: string; diagnosed_on: string | null; created_at: string }>;
  medications: Array<{ id: number; name: string; dose: string; frequency: string; notes: string; created_at: string }>;
};

export type PatientMedicalWriteInput = {
  has_opg?: boolean;
  allergies?: Array<{ substance: string; reaction?: string; severity?: string; notes?: string }>;
  conditions?: Array<{ name: string; description?: string; diagnosed_on?: string | null }>;
  medications?: Array<{ name: string; dose?: string; frequency?: string; notes?: string }>;
};

export type PatientWriteInput = {
  national_id?: string;
  alternate_identifier?: string;
  first_name?: string;
  last_name?: string;
  gender?: string;
  birth_date_jalali?: string;
  father_name?: string;
  address?: string;
  landline?: string;
  mobile?: string;
  occupation?: string;
  education?: string;
  marital_status?: string;
  referral_source?: string;
  organization_id?: number | null;
  primary_doctor_id?: string | null;
};

export type PatientListQuery = {
  q?: string;
  gender?: string;
  ordering?: 'file_number' | '-file_number' | 'first_name' | '-first_name' | 'last_name' | '-last_name' | 'created_at' | '-created_at';
  page?: number;
  page_size?: number;
};

function queryString(query: Record<string, string | number | undefined>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== '') params.set(key, String(value));
  }
  const value = params.toString();
  return value ? `?${value}` : '';
}

export const patientsApi = {
  list(query: PatientListQuery = {}): Promise<ApiPage<ApiPatient>> {
    return apiRequest(`api/v1/patients/${queryString(query)}`);
  },
  get(patientId: string): Promise<ApiPatient> {
    return apiRequest(`api/v1/patients/${encodeURIComponent(patientId)}/`);
  },
  create(input: PatientWriteInput): Promise<{ id: string; file_number: number }> {
    return apiRequest('api/v1/patients/', { method: 'POST', body: JSON.stringify(input) });
  },
  getMedical(patientId: string): Promise<ApiPatientMedical> {
    return apiRequest(`api/v1/patients/${encodeURIComponent(patientId)}/medical/`);
  },
  updateMedical(patientId: string, input: PatientMedicalWriteInput): Promise<ApiPatientMedical> {
    return apiRequest(`api/v1/patients/${encodeURIComponent(patientId)}/medical/`, {
      method: 'PUT',
      body: JSON.stringify(input),
    });
  },
  update(patientId: string, input: PatientWriteInput): Promise<ApiPatient> {
    return apiRequest(`api/v1/patients/${encodeURIComponent(patientId)}/`, {
      method: 'PATCH',
      body: JSON.stringify(input),
    });
  },
};
