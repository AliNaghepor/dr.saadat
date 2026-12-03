import { apiRequest } from './client';
import type { ApiPage } from './patients';


export type ApiPaymentChannel = {
  id: string;
  name: string;
  channel_type: 'card_terminal' | 'bank_account';
  terminal_identifier: string;
  bank_name: string;
  is_active: boolean;
  notes: string;
  created_by_id: number;
  updated_by_id: number;
  created_at: string;
  updated_at: string;
};

export type PatientPaymentCreateInput = {
  patient_id: string;
  cash_amount_rial: number;
  card_amount_rial: number;
  transfer_amount_rial: number;
  payment_channel_id: string | null;
  tracking_number: string;
  bank_account_channel_id: string | null;
  payment_reference: string;
  source_key: string;
  description: string;
};

export type PatientPaymentReceipt = {
  ledger_entry_id: string;
  patient_id: string;
  amount_rial: number;
  cash_amount_rial: number;
  card_amount_rial: number;
  transfer_amount_rial: number;
  payment_channel_id: string | null;
  tracking_number: string;
  bank_account_channel_id: string | null;
  payment_reference: string;
  cashbox_movement_id: string | null;
  created_at: string;
};

export const financeApi = {
  listPaymentChannels(): Promise<ApiPage<ApiPaymentChannel>> {
    return apiRequest('api/v1/finance/payment-channels/?active_only=true&page=1&page_size=50');
  },
  recordPatientPayment(input: PatientPaymentCreateInput): Promise<PatientPaymentReceipt> {
    return apiRequest('api/v1/finance/patient-payments/', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },
};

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
