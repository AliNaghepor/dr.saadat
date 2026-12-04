import { apiRequest } from './client';
import type { ApiPage } from './patients';

export type ApiStaffStatus = 'active' | 'inactive' | 'on_leave' | 'terminated';

export type ApiStaffMember = {
  id: string;
  full_name: string;
  phone: string;
  mobile: string;
  position_code: string;
  status: ApiStaffStatus;
  start_date: string | null;
  end_date: string | null;
  linked_user: number | null;
  notes: string;
  created_at: string;
  updated_at: string;
};

export type StaffWriteInput = {
  full_name: string;
  phone?: string;
  mobile?: string;
  position_code: string;
  status?: ApiStaffStatus;
  start_date?: string | null;
  end_date?: string | null;
  notes?: string;
};

export type StaffListQuery = {
  q?: string;
  status?: ApiStaffStatus;
  position_code?: string;
  page?: number;
  page_size?: number;
};

function queryString(query: StaffListQuery): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== '') params.set(key, String(value));
  }
  const value = params.toString();
  return value ? '?' + value : '';
}

/**
 * Operational staff directory. This is intentionally separate from doctor
 * profiles, authentication users, shifts and payroll resources.
 */
export const staffApi = {
  list(query: StaffListQuery = {}): Promise<ApiPage<ApiStaffMember>> {
    return apiRequest('api/v1/staff/' + queryString(query));
  },
  get(staffId: string): Promise<ApiStaffMember> {
    return apiRequest('api/v1/staff/' + encodeURIComponent(staffId) + '/');
  },
  create(input: StaffWriteInput): Promise<ApiStaffMember> {
    return apiRequest('api/v1/staff/', { method: 'POST', body: JSON.stringify(input) });
  },
  update(staffId: string, input: Partial<StaffWriteInput>): Promise<ApiStaffMember> {
    return apiRequest('api/v1/staff/' + encodeURIComponent(staffId) + '/', {
      method: 'PATCH',
      body: JSON.stringify(input),
    });
  },
};
