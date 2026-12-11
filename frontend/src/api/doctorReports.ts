import { apiRequest } from './client';
import type { ApiPage } from './patients';

export type DoctorPerformance = {
  doctor_id: string; doctor_name: string; date_from: string; date_to: string;
  item_count: number; completed_item_count: number; completed_patient_count: number;
  items_by_status: Record<string, number>;
  gross_rial: number; discount_rial: number; patient_share_rial: number; insurance_share_rial: number;
  insurance_only_waiver_rial: number; free_patient_share_rial: number; insured_patient_share_rial: number;
  insurance_only_included: boolean;
};
export type CommissionBucket = 'free' | 'franchise' | 'insurance';
export type CommissionCadence = 'monthly' | 'quarterly' | 'manual';
export type CommissionRate = {
  id: string; doctor_id: string; doctor_name: string; effective_from: string; effective_to: string | null;
  free_rate: string; franchise_rate: string; insurance_rate: string;
  insurance_basis: 'performed_value' | 'insurer_received';
  free_payout_cadence: CommissionCadence; franchise_payout_cadence: CommissionCadence; insurance_payout_cadence: CommissionCadence;
};
export type CommissionAccrual = {
  id: string; doctor_id: string; doctor_name: string; period_key: string; bucket: CommissionBucket;
  basis_amount_rial: number; applied_rate: string; calculated_amount_rial: number;
  paid_amount_rial: number; outstanding_amount_rial: number; payout_cadence: CommissionCadence;
  source_snapshot: { treatment_name?: string; treatment_date?: string };
};
export type CommissionPayment = {
  id: string; doctor_id: string; doctor_name: string; period_key: string; payment_date: string;
  amount_rial: number; payment_method: string; tracking_reference: string;
  reverses_payment_id: string | null; reversal_reason: string;
  allocations: Array<{ id: string; bucket: CommissionBucket; amount_rial: number; remaining_reversible_amount_rial: number }>;
};
export type CommissionRateInput = Omit<CommissionRate, 'id' | 'doctor_name'>;
export type CommissionGenerationResult = {
  period_key: string; inserted_count: number; already_generated_count: number;
  missing_rate_count: number; totals_rial: Record<CommissionBucket, number>;
};
export type CommissionPaymentInput = {
  request_id: string; doctor_id: string; period_key: string; payment_date: string;
  amount_rial: number; payment_method: 'cash' | 'card' | 'transfer' | 'other';
  tracking_reference: string; payment_channel_id: string | null;
  allocation_items: Array<{ accrual_id: string; amount_rial: number }>;
};
export type CommissionReversalInput = {
  request_id: string; reversal_date: string; amount_rial: number; reason: string;
  allocation_items: Array<{ allocation_id: string; amount_rial: number }>;
};
type HistoryQuery = { doctor_id: string; period_key?: string; page: number; page_size: number };
const base = 'api/v1/staff/payroll/doctor-commission/';
function query(values: Record<string, string | number | undefined>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) if (value !== undefined && value !== '') params.set(key, String(value));
  return '?' + params.toString();
}
export const doctorReportsApi = {
  createRate(input: CommissionRateInput): Promise<{id:string; doctor_id:string}> {
    return apiRequest(base + 'rates/', {method:'POST', body:JSON.stringify(input)});
  },
  generate(input: {doctor_id:string; period_key:string}): Promise<CommissionGenerationResult> {
    return apiRequest(base + 'accruals/', {method:'POST', body:JSON.stringify(input)});
  },
  recordPayment(input: CommissionPaymentInput): Promise<{id:string; expense_id:string; amount_rial:number; outstanding_amount_rial:number}> {
    return apiRequest(base + 'payments/', {method:'POST', body:JSON.stringify(input)});
  },
  reversePayment(id:string,input:CommissionReversalInput): Promise<{id:string; reverses_payment_id:string; amount_rial:number}> {
    return apiRequest(base + 'payments/' + encodeURIComponent(id) + '/reversals/', {method:'POST', body:JSON.stringify(input)});
  },
  performance(input: { doctor_id: string; date_from: string; date_to: string }): Promise<DoctorPerformance> {
    return apiRequest('api/v1/finance/reports/doctor-performance/' + query(input));
  },
  rates(input: Omit<HistoryQuery, 'period_key'>): Promise<ApiPage<CommissionRate>> { return apiRequest(base + 'rates/' + query(input)); },
  accruals(input: HistoryQuery): Promise<ApiPage<CommissionAccrual>> { return apiRequest(base + 'accruals/' + query(input)); },
  payments(input: HistoryQuery): Promise<ApiPage<CommissionPayment>> { return apiRequest(base + 'payments/' + query(input)); },
};
