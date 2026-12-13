import { apiRequest } from './client';
import type { ApiPage } from './patients';

export type LaboratoryOrder = {
  id: string;
  patient_id: string;
  tracking_code?: string | null;
  work_types?: string[];
  tooth_numbers?: number[];
  shade?: string;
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
type StructuredLaboratoryFields = { work_types: string[]; tooth_numbers: number[]; shade: string };
type LaboratoryDispatchFields = Pick<LaboratoryOrder, 'laboratory_name' | 'sent_on' | 'expected_on' | 'note'>;
export type LaboratoryCreateInput = LaboratoryDispatchFields & { patient_id: string } & (
  {work_description: string} | StructuredLaboratoryFields
);
export type LaboratoryUpdateInput = { updated_at: string } & (
  { expected_on: string; note: string } |
  (LaboratoryDispatchFields & StructuredLaboratoryFields) |
  { status: 'received'; received_on: string } |
  { status: 'cancelled'; reason: string }
);
export type LaboratoryBoardQuery = { page: number; page_size: number; q?: string; laboratory?: string; work?: string; from?: string; to?: string; view?: string };
export type LaboratoryBoardOrder = LaboratoryOrder & {
  order_reference: string|null;
  patient: { id: string; name: string; file_number: string; national_id: string; alternate_identifier: string;
    mobile: string; landline: string; birth_date: string|null; doctor: string } | null;
  history: Array<{ kind: 'created'|'received'|'cancelled'|'edited'; occurred_at: string; tracking_code: string|null; reason: string }>;
};
export type LaboratoryBoard = ApiPage<LaboratoryBoardOrder> & {
  counts: Record<'total'|'waiting'|'today'|'overdue',number>; clinic_today: string; laboratories: string[]; work_types: string[];
};
export const LABORATORY_CHANGED = 'clinic:laboratory-changed';
const base = 'api/v1/treatments/laboratory-orders/';
export const laboratoryApi = {
  board(params: LaboratoryBoardQuery): Promise<LaboratoryBoard> {
    const query = new URLSearchParams({ board: 'true' });
    for (const [key, value] of Object.entries(params)) if (value !== undefined && value !== '') query.set(key, String(value));
    return apiRequest(base + '?' + query.toString());
  },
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
