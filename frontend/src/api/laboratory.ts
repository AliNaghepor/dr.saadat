import { apiRequest } from './client';
import type { ApiPage } from './patients';

export type LaboratoryOrder = {
  id: string;
  patient_id: string;
  laboratory_name: string;
  work_description: string;
  sent_on: string;
  expected_on: string;
  received_on: string | null;
  status: 'sent' | 'received' | 'cancelled';
  note: string;
  created_at: string;
  updated_at: string;
  is_overdue: boolean;
  overdue_days: number;
};
export type LaboratoryCreateInput = Pick<LaboratoryOrder, 'patient_id' | 'laboratory_name' | 'work_description' | 'sent_on' | 'expected_on' | 'note'>;
export type LaboratoryUpdateInput = { updated_at: string } & (
  { expected_on: string; note: string } |
  { status: 'received'; received_on: string } |
  { status: 'cancelled'; reason: string }
);
export const LABORATORY_CHANGED = 'clinic:laboratory-changed';
const base = 'api/v1/treatments/laboratory-orders/';
export const laboratoryApi = {
  list(params: { patient_id?: string; overdue?: boolean; status?: LaboratoryOrder['status']; page: number; page_size: number }): Promise<ApiPage<LaboratoryOrder>> {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) if (value !== undefined) query.set(key, String(value));
    return apiRequest(base + '?' + query.toString());
  },
  create(input: LaboratoryCreateInput): Promise<LaboratoryOrder> {
    return apiRequest(base, { method: 'POST', body: JSON.stringify(input) });
  },
  update(id: string, input: LaboratoryUpdateInput): Promise<LaboratoryOrder> {
    return apiRequest(base + encodeURIComponent(id) + '/', { method: 'PATCH', body: JSON.stringify(input) });
  },
};
