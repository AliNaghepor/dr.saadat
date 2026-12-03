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

export type DoctorListQuery = {
  q?: string;
  page?: number;
  page_size?: number;
  include_inactive?: boolean;
};

function queryString(query: DoctorListQuery): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== '') params.set(key, String(value));
  }
  const value = params.toString();
  return value ? '?' + value : '';
}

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
  list(query: DoctorListQuery = {}): Promise<ApiPage<ApiDoctor>> {
    return apiRequest('api/v1/doctors/' + queryString(query));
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
