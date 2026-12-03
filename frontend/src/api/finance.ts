import { apiRequest } from './client';

export type PaymentBreakdownReport = {
  date_from: string | null;
  date_to: string | null;
  patient_receipts: {
    count: number;
    cash_amount_rial: number;
    card_amount_rial: number;
    bank_transfer_amount_rial: number;
    unclassified_count: number;
    unclassified_amount_rial: number;
    total_amount_rial: number;
  };
  discounts: {
    treatment_item_count: number;
    treatment_amount_rial: number;
    ledger_entry_count: number;
    ledger_amount_rial: number;
    total_amount_rial: number;
  };
  insurance_only_waivers: {
    count: number;
    amount_rial: number;
  };
  insurance_receipts: {
    count: number;
    amount_rial: number;
    allocated_amount_rial: number;
    unallocated_amount_rial: number;
  };
};

export type PaymentBreakdownQuery = {
  date_from?: string;
  date_to?: string;
};

function queryString(query: PaymentBreakdownQuery): string {
  const params = new URLSearchParams();
  if (query.date_from) params.set('date_from', query.date_from);
  if (query.date_to) params.set('date_to', query.date_to);
  const value = params.toString();
  return value ? `?${value}` : '';
}

/** Read-only, permission-protected server financial report. Amounts are Rial. */
export const financeReportsApi = {
  paymentBreakdown(query: PaymentBreakdownQuery = {}): Promise<PaymentBreakdownReport> {
    return apiRequest(`api/v1/finance/reports/payment-breakdown/${queryString(query)}`);
  },
};
