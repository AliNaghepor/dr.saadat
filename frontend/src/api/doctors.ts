import { apiRequest } from './client';
import type { ApiPage } from './patients';

export type ApiDoctor = {
  id: string;
  first_name: string;
  last_name: string;
  license_number: string;
  specialty: string;
  phone: string;
  email: string;
  notes: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
};

export type DoctorWriteInput = {
  first_name: string;
  last_name: string;
  license_number?: string;
  specialty?: string;
  phone?: string;
  email?: string;
  notes?: string;
  is_active?: boolean;
};

export const doctorsApi = {
  list(): Promise<ApiPage<ApiDoctor>> {
    return apiRequest('api/v1/doctors/');
  },
  get(doctorId: string): Promise<ApiDoctor> {
    return apiRequest(`api/v1/doctors/${encodeURIComponent(doctorId)}/`);
  },
  create(input: DoctorWriteInput): Promise<ApiDoctor> {
    return apiRequest('api/v1/doctors/', { method: 'POST', body: JSON.stringify(input) });
  },
  update(doctorId: string, input: Partial<DoctorWriteInput>): Promise<ApiDoctor> {
    return apiRequest(`api/v1/doctors/${encodeURIComponent(doctorId)}/`, {
      method: 'PATCH',
      body: JSON.stringify(input),
    });
  },
};
