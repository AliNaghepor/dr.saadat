import { apiRequest } from './client';
import type { ApiPage } from './patients';

export type CompensationModel = 'fixed' | 'fixed_overtime' | 'hourly' | 'shift';
export type AttendanceState = 'present' | 'absent' | 'late' | 'leave' | 'holiday';
export type CompensationInput = { staff_id: string; effective_from: string; effective_to: string | null; compensation_model: CompensationModel; base_amount_rial: number; overtime_rate_rial: number; reason: string };
export type CompensationTerm = CompensationInput & { id: string; staff_name: string; created_at: string };
export type ShiftInput = { staff_id: string; work_date: string; start_time: string; end_time: string; attendance_state: AttendanceState; overtime_minutes: number; notes: string; doctor_ids: string[] };
export type StaffShift = Omit<ShiftInput, 'doctor_ids'> & { id: string; staff_name: string; status: string; doctors: Array<{ doctor_id: string; name: string }> };
export type PayrollPeriod = { id: string; period_key: string; start_date: string; end_date: string; status: string };
export type AdjustmentInput = { staff_id: string; period_key: string; direction: 'addition' | 'deduction'; category_code: string; amount_rial: number; reason: string };
export type Adjustment = AdjustmentInput & { id: string; staff_name: string };
export type PayrollStatement = {
  id: string; period_key: string; staff_id: string; staff_name: string; position: string; revision: number; is_superseded: boolean;
  revision_reason: string | null; gross_amount_rial: number; deduction_amount_rial: number; net_amount_rial: number;
  paid_amount_rial: number; outstanding_amount_rial: number;
  attendance: { approved_shift_count: number; paid_shift_units: number; worked_minutes: number; overtime_minutes: number };
  lines: Array<{ code: string; amount_rial: string; direction?: string; reason?: string }>;
  payments: Array<{ id: string; payment_date: string; payment_method: string; amount_rial: number; tracking_reference: string }>;
};
export type StaffAdvance = { id: string; staff_id: string; staff_name: string; amount_rial: number; repaid_amount_rial: number; outstanding_amount_rial: number; reason: string; issued_date: string; expense_id: string | null; payment_method: string | null };
export type PayrollPaymentInput = { request_id: string; amount_rial: number; payment_method: 'cash' | 'card' | 'transfer' | 'other'; payment_date: string; tracking_reference: string; payment_channel_id: string | null };
const base = 'api/v1/staff/';
type PageQuery = { staff_id?: string; page: number; page_size: number };
function query(input: Record<string, string | number | undefined>): string {
  const values = new URLSearchParams();
  for (const [key, value] of Object.entries(input)) if (value !== undefined && value !== '') values.set(key, String(value));
  return '?' + values.toString();
}
function post<T>(path: string, input: unknown): Promise<T> {
  return apiRequest(base + path, { method: 'POST', body: JSON.stringify(input) });
}
export const payrollApi = {
  terms(input: PageQuery): Promise<ApiPage<CompensationTerm>> { return apiRequest(base + 'compensation-terms/' + query(input)); },
  createTerm(input: CompensationInput): Promise<{ id: string }> { return post('compensation-terms/', input); },
  shifts(input: PageQuery): Promise<ApiPage<StaffShift>> { return apiRequest(base + 'shifts/' + query(input)); },
  createShift(input: ShiftInput): Promise<{ id: string }> { return post('shifts/', input); },
  voidShift(id: string, reason: string): Promise<unknown> { return post('shifts/' + encodeURIComponent(id) + '/void/', { reason }); },
  periods(): Promise<PayrollPeriod[]> { return apiRequest(base + 'payroll/periods/'); },
  createPeriod(input: Omit<PayrollPeriod, 'id' | 'status'>): Promise<{ id: string }> { return post('payroll/periods/', input); },
  issuePeriod(id: string): Promise<{ statement_count: number }> { return post('payroll/periods/' + encodeURIComponent(id) + '/issue/', {}); },
  adjustments(input: PageQuery & { period_key?: string }): Promise<ApiPage<Adjustment>> { return apiRequest(base + 'payroll/adjustments/' + query(input)); },
  createAdjustment(input: AdjustmentInput & { request_id: string }): Promise<{ id: string }> { return post('payroll/adjustments/', input); },
  statements(input: PageQuery & { period_key?: string }): Promise<ApiPage<PayrollStatement>> { return apiRequest(base + 'payroll/statements/' + query(input)); },
  correctStatement(id: string, input: Pick<AdjustmentInput, 'direction' | 'amount_rial' | 'reason'>): Promise<{ statement: PayrollStatement }> { return post('payroll/statements/' + encodeURIComponent(id) + '/corrections/', input); },
  payStatement(id: string, input: PayrollPaymentInput): Promise<{ id: string; outstanding_amount_rial: number }> { return post('payroll/statements/' + encodeURIComponent(id) + '/payments/', input); },
  createAdvance(input: Omit<PayrollPaymentInput, 'payment_date'> & {staff_id:string; issued_date:string; reason:string}): Promise<{id:string; amount_rial:number}> { return post('payroll/advances/',input); },
  deductAdvance(id:string,input:{request_id:string;amount_rial:number;period_key:string;repayment_date:string}): Promise<{outstanding_amount_rial:number}> { return post('payroll/advances/'+encodeURIComponent(id)+'/repayments/',input); },
  advances(): Promise<StaffAdvance[]> { return apiRequest(base + 'payroll/advances/'); },
};
