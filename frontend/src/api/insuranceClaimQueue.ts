import { apiRequest } from './client';
import { insuranceClaimsApi } from './insurance';
import type { ApiPage } from './patients';

export const CLAIM_QUEUE_BATCH_LIMIT = 100;
export const CLAIM_QUEUE_PAGE_SIZE = 25;

export type ClaimQueueRow = {
  referral_id: string;
  referral_number: string;
  referral_issued_on: string | null;
  patient_physical_receipt: { before: boolean; after: boolean; cbct: boolean } | null;
  patient: { file_number: string; full_name: string } | null;
  service_count: number;
  claimed_amount_rial: string;
};

export const insuranceClaimQueueApi = {
  list(insurerId: string, page = 1, search = ''): Promise<ApiPage<ClaimQueueRow>> {
    const query = new URLSearchParams({
      insurer_id: insurerId, page: String(page), page_size: String(CLAIM_QUEUE_PAGE_SIZE),
    });
    if (search) query.set('q', search);
    return apiRequest('api/v1/insurance/claims/queue/?' + query);
  },
  submit(insurerId: string, referralIds: string[], sentOn?: string) {
    const input = { insurer_id: insurerId, referral_ids: referralIds, unclaimed_only: true as const, ...(sentOn ? { sent_on: sentOn } : {}) };
    return insuranceClaimsApi.createClaimBatch(input);
  },
};
