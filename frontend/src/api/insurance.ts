import { apiRequest } from './client';
import type { ApiPage, ApiPatient } from './patients';

export type ApiTariff = {
  id: string;
  code: string;
  name: string;
  category_id: string;
  category_code: string;
  category_name: string;
  description: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
};

export type ApiInsuranceReferral = {
  id: string;
  patient_id: string;
  contract_id: string | null;
  insurer_id: string;
  expires_at: string | null;
  insurer_name: string;
  referral_number: string;
  policy_number: string;
  cap_amount_rial: number;
  franchise_percent: string;
  created_at: string;
  updated_at?: string;
  available_for_service?: boolean;
  issued_on?: string|null;
  expiry_date: string | null;
  is_sent: boolean;
  sent_at: string | null;
  used_cap_rial: number;
  remaining_cap_rial: number;
  alerts: string[];
  notes: string;
};

export type ApiInsurerTariffItem = {
  id: string;
  code: string;
  description: string;
  price_rial: number;
  created_at: string;
};

export type ApiSelectableInsurerTariff = Pick<ApiInsurerTariffItem, 'id' | 'code' | 'description' | 'price_rial'> & {
  insurer_id: string;
  insurer_name: string;
  version_number: number;
};

export type ApiInsurerTariffVersion = {
  id: string;
  insurer_id: string;
  version_number: number;
  is_active: boolean;
  notes: string;
  items: ApiInsurerTariffItem[];
  created_by_id: number;
  created_at: string;
};

export type ApiTariffVersion = {
  id: string;
  tariff_id: string;
  tariff_code: string;
  tariff_name: string;
  version_number: number;
  price_rial: number;
  valid_from: string;
  valid_to: string | null;
  notes: string;
  created_by_id: number;
  created_at: string;
};


export type ApiInsurer = {
  id: string;
  code: string;
  name: string;
  contact_person: string;
  phone: string;
  email: string;
  address: string;
  notes: string;
  is_active: boolean;
};

export type ApiInsuranceClaimReview = {
  id: string;
  approved_amount_rial: number;
  rejected_amount_rial: number;
  rejection_reason: string;
  reviewed_by_id: number;
  reviewed_at: string;
  note: string;
};

export type ApiInsuranceClaimLine = {
  id: string;
  referral_id: string;
  referral_number: string;
  treatment_item_id: string;
  patient_id: string;
  patient_name?: string;
  file_number?: string;
  referral_issued_on?: string | null;
  franchise_percent?: string | null;
  treatment_date: string;
  service_snapshot: {
    treatment_name?: string;
    treatment_code?: string;
    claim_service_code?: string;
    claim_service_name?: string;
    claim_service_price_rial?: string;
    treatment_price_rial?: string;
    insurance_share_rial?: string;
    patient_share_rial?: string;
    doctor_name?: string;
    medical_license?: string;
    insurance_only?: boolean;
    teeth?: Array<{ fdi_code: string; surface_code: string }>;
  };
  claimed_amount_rial: number;
  approved_amount_rial: number;
  rejected_amount_rial: number;
  received_amount_rial: number;
  status: string;
  reviews: ApiInsuranceClaimReview[];
  created_at: string;
};

export type ApiInsuranceClaimBatch = {
  id: string;
  batch_number: string;
  insurer_id: string;
  insurer_name: string;
  status: 'submitted' | 'partially_reviewed' | 'reviewed' | 'partially_paid' | 'paid' | string;
  submitted_at: string;
  sent_on: string | null;
  documents_delivered_on: string | null;
  tracking_code?: string | null;
  submitted_by_id: number;
  submitted_by_name?: string;
  created_by_id: number;
  note: string;
  claimed_total_rial: number;
  approved_total_rial: number;
  received_total_rial: number;
  lines: ApiInsuranceClaimLine[];
  created_at: string;
};

export type ApiInsuranceReceiptAllocation = {
  id: string;
  claim_line_id: string;
  claim_batch_number: string;
  treatment_item_id: string;
  amount_rial: number;
  allocated_by_id: number;
  created_at: string;
};

export type ApiInsuranceReceipt = {
  id: string;
  insurer_id: string;
  insurer_name: string;
  receipt_number: string;
  received_date: string;
  amount_rial: number;
  reference: string;
  note: string;
  recorded_by_id: number;
  allocated_amount_rial: number;
  unallocated_amount_rial: number;
  allocations: ApiInsuranceReceiptAllocation[];
  created_at: string;
};

export type InsuranceClaimBatchCreateInput = {
  insurer_id: string;
  referral_ids: string[];
  sent_on?: string;
  note?: string;
};

export type InsuranceClaimReviewInput = {
  decisions: Array<{
    claim_line_id: string;
    approved_amount_rial: number;
    rejected_amount_rial: number;
    rejection_reason?: string;
    note?: string;
  }>;
};

export type InsuranceReceiptCreateInput = {
  insurer_id: string;
  receipt_number: string;
  received_date: string;
  amount_rial: number;
  reference?: string;
  note?: string;
  allocations: Array<{ claim_line_id: string; amount_rial: number }>;
};

export type InsuranceBatchReviewBucket = '' | 'pending' | 'accepted' | 'rejected';
export type InsuranceBatchReviewCounts = { total: number; pending: number; accepted: number; rejected: number };
export type InsurancePrintPatient = Pick<ApiPatient, 'id' | 'first_name' | 'last_name' | 'file_number' | 'national_id' | 'mobile' | 'landline'>;
export type InsuranceBatchQuery = {
  insurer_id?: string; status?: string; page?: number; page_size?: number;
  q?: string; sent_from?: string; sent_until?: string; bucket?: InsuranceBatchReviewBucket;
};

export const insuranceClaimsApi = {
  listInsurers(page=1): Promise<ApiPage<ApiInsurer>> {
    return apiRequest('api/v1/insurance/insurers/?is_active=true&page='+page+'&page_size=50');
  },
  listClaimBatches(query: InsuranceBatchQuery = {}): Promise<ApiPage<ApiInsuranceClaimBatch> & {review_counts?:InsuranceBatchReviewCounts}> {
    const params = new URLSearchParams();
    if (query.insurer_id) params.set('insurer_id', query.insurer_id);
    if (query.status) params.set('status', query.status);
    if (query.q) params.set('q', query.q);
    if (query.sent_from) params.set('sent_from', query.sent_from);
    if (query.sent_until) params.set('sent_until', query.sent_until);
    if (query.bucket) params.set('bucket', query.bucket);
    params.set('page', String(query.page ?? 1));
    params.set('page_size', String(query.page_size ?? 20));
    return apiRequest(`api/v1/insurance/claims/batches/?${params.toString()}`);
  },
  createClaimBatch(input: InsuranceClaimBatchCreateInput): Promise<ApiInsuranceClaimBatch> {
    return apiRequest('api/v1/insurance/claims/batches/', { method: 'POST', body: JSON.stringify(input) });
  },
  getReferralPrintPatient(batchId: string, referralId: string): Promise<InsurancePrintPatient> {
    return apiRequest(`api/v1/insurance/claims/batches/${encodeURIComponent(batchId)}/referrals/${encodeURIComponent(referralId)}/print-patient/`);
  },
  updateClaimBatchDates(batchId: string, input: { sent_on?: string; documents_delivered_on?: string | null }): Promise<ApiInsuranceClaimBatch> {
    return apiRequest(`api/v1/insurance/claims/batches/${encodeURIComponent(batchId)}/`, { method: 'PATCH', body: JSON.stringify(input) });
  },
  reviewClaimBatch(batchId: string, input: InsuranceClaimReviewInput): Promise<ApiInsuranceClaimBatch> {
    return apiRequest(`api/v1/insurance/claims/batches/${encodeURIComponent(batchId)}/review/`, { method: 'POST', body: JSON.stringify(input) });
  },
  listReceipts(query: { insurer_id?: string; received_date?: string; page?: number; page_size?: number } = {}): Promise<ApiPage<ApiInsuranceReceipt>> {
    const params = new URLSearchParams();
    if (query.insurer_id) params.set('insurer_id', query.insurer_id);
    if (query.received_date) params.set('received_date', query.received_date);
    params.set('page', String(query.page ?? 1));
    params.set('page_size', String(query.page_size ?? 20));
    return apiRequest(`api/v1/insurance/receipts/?${params.toString()}`);
  },
  createReceipt(input: InsuranceReceiptCreateInput): Promise<ApiInsuranceReceipt> {
    return apiRequest('api/v1/insurance/receipts/', { method: 'POST', body: JSON.stringify(input) });
  },
};

export const insuranceApi = {
  searchInsurerTariffs(params: { q: string; insurer_id?: string; max_price_rial?: number; page?: number; page_size?: number }): Promise<ApiPage<ApiSelectableInsurerTariff>> {
    const query = new URLSearchParams({ q: params.q });
    if (params.insurer_id) query.set('insurer_id', params.insurer_id);
    if (params.max_price_rial !== undefined) query.set('max_price_rial', String(params.max_price_rial));
    if (params.page) query.set('page', String(params.page));
    if (params.page_size) query.set('page_size', String(params.page_size));
    return apiRequest('api/v1/insurance/tariff-items/?' + query.toString());
  },
  listInsurerTariffVersions(insurerId: string): Promise<ApiPage<ApiInsurerTariffVersion>> {
    const query = new URLSearchParams({ is_active: 'true', page: '1', page_size: '20' });
    return apiRequest(`api/v1/insurance/insurers/${encodeURIComponent(insurerId)}/tariff-versions/?${query.toString()}`);
  },
  changeReferralSubmission(referralId: string, action: 'submit' | 'revert', note: string): Promise<ApiInsuranceReferral> {
    return apiRequest(`api/v1/insurance/referrals/${encodeURIComponent(referralId)}/${action}/`, {
      method: 'POST', body: JSON.stringify({ note }),
    });
  },
  listPatientReferrals(patientId: string): Promise<ApiInsuranceReferral[]> {
    const query = new URLSearchParams({ patient_id: patientId });
    return apiRequest(`api/v1/insurance/referrals/?${query.toString()}`);
  },
  listTariffs(params: { q?: string; page?: number; page_size?: number } = {}): Promise<ApiPage<ApiTariff>> {
    const query = new URLSearchParams();
    if (params.q) query.set('q', params.q);
    query.set('is_active', 'true');
    if (params.page) query.set('page', String(params.page));
    if (params.page_size) query.set('page_size', String(params.page_size));
    return apiRequest(`api/v1/insurance/tariffs/?${query.toString()}`);
  },
  resolveTariffVersion(tariffId: string, onDate: string): Promise<ApiTariffVersion> {
    const query = new URLSearchParams({ on: onDate });
    return apiRequest(`api/v1/insurance/tariffs/${encodeURIComponent(tariffId)}/version/?${query.toString()}`);
  },
};
