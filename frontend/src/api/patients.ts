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

export type PatientFinancialSummary = {
  balance_rial: number;
  installment_remaining_rial: number;
  non_installment_debt_rial?: number;
  credit_rial?: number;
  installment_reconciliation_gap_rial?: number;
};

export type ApiPatient = {
  id: string;
  operation_id?: string;
  tracking_code?: string|null;
  file_number: number | string;
  last_visit?: string|null;
  insurer_name?: string|null;
  financial_summary?: PatientFinancialSummary;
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
  physical_pre_treatment_photo_received?: boolean;
  physical_post_treatment_photo_received?: boolean;
  physical_cbct_received?: boolean;
  organization_id: number | null;
  organization_name: string | null;
  primary_doctor_id: string | null;
  primary_doctor: ApiDoctorSummary | null;
  created_at: string;
  updated_at: string;
};


export type ApiPatientMedical = {
  operation_id?: string;
  tracking_code?: string|null;
  version?: string;
  confirmed_absent?: string[];
  has_opg: boolean;
  physical_pre_treatment_photo_received?: boolean;
  physical_post_treatment_photo_received?: boolean;
  physical_cbct_received?: boolean;
  allergies: Array<{ id: number; substance: string; reaction: string; severity: string; notes: string; created_at: string }>;
  conditions: Array<{ id: number; name: string; description: string; diagnosed_on: string | null; created_at: string }>;
  medications: Array<{ id: number; name: string; dose: string; frequency: string; notes: string; created_at: string }>;
};

export type PatientMedicalWriteInput = {
  confirmed_absent?: string[];
  has_opg?: boolean;
  physical_pre_treatment_photo_received?: boolean;
  physical_post_treatment_photo_received?: boolean;
  physical_cbct_received?: boolean;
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
  physical_pre_treatment_photo_received?: boolean;
  physical_post_treatment_photo_received?: boolean;
  physical_cbct_received?: boolean;
  organization_id?: number | null;
  primary_doctor_id?: string | null;
  medical_update?: Pick<PatientMedicalWriteInput,'allergies'|'conditions'|'medications'>;
};

export type PatientChange = {
  operation_id:string; tracking_code?:string|null; section:'medical'|'profile'|'profile_and_medical'|'documents'; occurred_at:string; actor:string|null; fields:string[];
};

export type PatientListQuery = {
  q?: string;
  match?: 'first';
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

export type PatientAssignmentDoctor = {id: string; full_name: string};

export const patientsApi = {
  listAssignmentDoctors(page: number): Promise<ApiPage<PatientAssignmentDoctor>> {
    return apiRequest(`api/v1/patients/assignment-doctors/?page_size=50&page=${page}`);
  },
  list(query: PatientListQuery = {}): Promise<ApiPage<ApiPatient>> {
    return apiRequest(`api/v1/patients/${queryString(query)}`);
  },
  get(patientId: string): Promise<ApiPatient> {
    return apiRequest(`api/v1/patients/${encodeURIComponent(patientId)}/`);
  },
  create(input: PatientWriteInput & { initial_medical?: Pick<PatientMedicalWriteInput, 'allergies' | 'conditions' | 'medications'> }): Promise<{ id: string; file_number: number }> {
    return apiRequest('api/v1/patients/', { method: 'POST', body: JSON.stringify(input) });
  },
  getMedical(patientId: string): Promise<ApiPatientMedical> {
    return apiRequest(`api/v1/patients/${encodeURIComponent(patientId)}/medical/`);
  },
  getChange(patientId:string, operationId:string):Promise<PatientChange> {
    return apiRequest('api/v1/patients/'+encodeURIComponent(patientId)+'/changes/'+encodeURIComponent(operationId)+'/');
  },
  updateMedical(patientId: string, input: PatientMedicalWriteInput, version?:string): Promise<ApiPatientMedical> {
    return apiRequest(`api/v1/patients/${encodeURIComponent(patientId)}/medical/`, {
      method: 'PUT',
      headers: version?{'X-DR-Patient-Version':version}:undefined,
      body: JSON.stringify(input),
    });
  },
  update(patientId: string, input: PatientWriteInput, expectedVersion?: string): Promise<ApiPatient> {
    return apiRequest(`api/v1/patients/${encodeURIComponent(patientId)}/`, {
      method: 'PATCH',
      headers: expectedVersion ? {'X-DR-Patient-Version': expectedVersion} : undefined,
      body: JSON.stringify(input),
    });
  },
};


export type PatientOptionCategory = 'occupation' | 'education' | 'marital_status' | 'referral_source';
export type PatientOption = {
  id: number; category: PatientOptionCategory; value: string; label: string;
  is_active: boolean; sort_order: number;
};
export const patientOptionsApi = {
  list(includeInactive = false): Promise<PatientOption[]> {
    return apiRequest('api/v1/patients/options/' + (includeInactive ? '?include_inactive=true' : ''));
  },
  create(input: Pick<PatientOption,'category'|'value'|'label'> & {sort_order?:number}): Promise<PatientOption> {
    return apiRequest('api/v1/patients/options/', {method:'POST', body:JSON.stringify(input)});
  },
  update(id: number, input: Partial<Pick<PatientOption,'label'|'is_active'|'sort_order'>>): Promise<PatientOption> {
    return apiRequest('api/v1/patients/options/' + id + '/', {method:'PATCH', body:JSON.stringify(input)});
  },
};

export type PatientOrganization = { id: number; name: string; is_active: boolean };
export async function listPatientOrganizations(page: number): Promise<ApiPage<PatientOrganization>> {
  return apiRequest('api/v1/organizations/?page_size=50&page=' + page);
}
