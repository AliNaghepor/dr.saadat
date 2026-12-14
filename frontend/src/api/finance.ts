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
  salary_amount_rial?: number;
  payment_channel_id: string | null;
  tracking_number: string;
  bank_account_channel_id: string | null;
  payment_reference: string;
  source_key: string;
  description: string;
  discount_amount_rial?: number;
  discount_reason?: string;
};

export type PatientPaymentReceipt = {
  tracking_serial?: number | null;
  ledger_entry_id: string | null;
  patient_id: string;
  amount_rial: number;
  cash_amount_rial: number;
  card_amount_rial: number;
  transfer_amount_rial: number;
  salary_amount_rial?: number;
  payment_channel_id: string | null;
  tracking_number: string;
  bank_account_channel_id: string | null;
  payment_reference: string;
  cashbox_movement_id: string | null;
  created_at: string;
  discount_ledger_entry_id?: string | null;
  discount_amount_rial?: number;
  zero_receipt_id?: string | null;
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


export type ApiCashboxBalance = {
  cash_in_rial: number;
  cash_out_rial: number;
  balance_rial: number;
};

export type ApiCashboxMovement = {
  id: string;
  direction: 'in' | 'out' | string;
  movement_type: string;
  amount_rial: number;
  patient_payment_id: string | null;
  expense_id: string | null;
  expense_reversal_id: string | null;
  reason: string;
  created_by_id: number;
  created_at: string;
};

export type ApiOffsetPage<T> = {
  count: number;
  limit: number;
  offset: number;
  next_offset: number | null;
  results: T[];
};

export type ApiPatientPaymentListEntry = {
  can_correct?: boolean;
  tracking_serial?: number;
  has_installment_allocations?: boolean;
  ledger_entry_id: string;
  patient_id: string;
  patient_file_number: string;
  patient_name?: string | null;
  receipt_discount?: { amount_rial: number; reason: string } | null;
  amount_rial: number;
  cash_amount_rial: number;
  card_amount_rial: number;
  transfer_amount_rial: number;
  salary_amount_rial?: number;
  payment_channel_id: string | null;
  payment_channel_name: string | null;
  tracking_number: string;
  bank_account_channel_id: string | null;
  bank_account_name: string | null;
  payment_reference: string;
  created_by: string;
  created_at: string;
};

export type ApiClinicExpense = {
  expense_id: string;
  expense_date: string;
  category: string;
  payee: string;
  description: string;
  amount_rial: number;
  reversed_amount_rial: number;
  net_amount_rial: number;
  payment_method: 'cash' | 'card' | 'transfer' | 'other' | string;
  payment_channel_id: string | null;
  payment_channel: string | null;
  payment_reference: string;
  reversals: Array<{
    id: string;
    reversal_date: string;
    amount_rial: number;
    reason: string;
    created_by: string;
    created_at: string;
  }>;
  created_by: string;
  created_at: string;
};

export type ApiClinicExpensePage = ApiOffsetPage<ApiClinicExpense> & {
  page_gross_amount_rial: number;
  page_reversed_amount_rial: number;
  page_net_amount_rial: number;
};

export type ApiCashboxMovementQuery = {
  date_from?: string;
  date_to?: string;
  direction?: 'in' | 'out';
  movement_type?: string;
  limit?: number;
  offset?: number;
};

export type ApiPatientPaymentListQuery = {
  patient_id?: string;
  date_from?: string;
  date_to?: string;
  tender_type?: string;
  payment_channel_id?: string;
  bank_account_channel_id?: string;
  limit?: number;
  offset?: number;
};

export type ApiClinicExpenseQuery = {
  date_from?: string;
  date_to?: string;
  category?: string;
  payment_method?: string;
  limit?: number;
  offset?: number;
};

export type ApiClinicExpenseCreateInput = {
  expense_date: string;
  category: string;
  payee?: string;
  description: string;
  amount_rial: number;
  payment_method: 'cash' | 'card' | 'transfer' | 'other';
  payment_channel_id?: string | null;
  payment_reference?: string;
  source_key: string;
};

export type ApiCashboxAdjustmentInput = {
  direction: 'in' | 'out';
  amount_rial: number;
  reason: string;
  source_key: string;
  opening_balance?: boolean;
};

export type ApiExpenseReversalInput = {
  reversal_date: string;
  amount_rial: number;
  reason: string;
  source_key: string;
};

export type ApiExpenseReversalReceipt = {
  id: string;
  expense_id: string;
  reversal_date: string;
  amount_rial: number;
  reason: string;
  cashbox_movement_id: string | null;
  created_at: string;
};

function financeQueryString(query: Record<string, string | number | undefined>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== '') params.set(key, String(value));
  }
  const value = params.toString();
  return value ? `?${value}` : '';
}

export const financeOperationsApi = {
  cashboxSummary(): Promise<ApiCashboxBalance> {
    return apiRequest('api/v1/finance/cashbox/');
  },
  listCashboxMovements(query: ApiCashboxMovementQuery = {}): Promise<ApiOffsetPage<ApiCashboxMovement>> {
    return apiRequest(`api/v1/finance/cashbox/movements/${financeQueryString(query)}`);
  },
  createCashboxAdjustment(input: ApiCashboxAdjustmentInput): Promise<ApiCashboxMovement> {
    return apiRequest('api/v1/finance/cashbox/adjustments/', { method: 'POST', body: JSON.stringify(input) });
  },
  listPatientPayments(query: ApiPatientPaymentListQuery = {}): Promise<ApiOffsetPage<ApiPatientPaymentListEntry>> {
    return apiRequest(`api/v1/finance/patient-payments/${financeQueryString(query)}`);
  },
  listExpenses(query: ApiClinicExpenseQuery = {}): Promise<ApiClinicExpensePage> {
    return apiRequest(`api/v1/finance/expenses/${financeQueryString(query)}`);
  },
  createExpense(input: ApiClinicExpenseCreateInput): Promise<{
    id: string; expense_date: string; category_label: string; payee_label: string;
    description: string; amount_rial: number; payment_method: string;
    payment_channel_id: string | null; payment_channel_name: string | null;
    payment_reference: string; cashbox_movement_id: string | null;
    created_by_id: number; created_at: string;
  }> {
    return apiRequest('api/v1/finance/expenses/', { method: 'POST', body: JSON.stringify(input) });
  },
  reverseExpense(expenseId: string, input: ApiExpenseReversalInput): Promise<ApiExpenseReversalReceipt> {
    return apiRequest(`api/v1/finance/expenses/${encodeURIComponent(expenseId)}/reversals/`, {
      method: 'POST', body: JSON.stringify(input),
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
    salary_amount_rial?: number;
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

export type ClinicReportSection = 'patients' | 'appointments' | 'treatments' | 'finance';
export type ClinicReport = {
  date_from: string | null;
  date_to: string | null;
  sections: {
    patients?: { created_count: number };
    appointments?: { total_count: number; by_status: Record<string, number> };
    treatments?: {
      session_count: number; item_count: number; completed_item_count: number;
      items_by_status: Record<string, number>;
      completed_treatment_price_snapshot_rial: number;
      completed_discount_snapshot_rial: number;
      completed_patient_share_snapshot_rial: number;
      completed_insurance_share_snapshot_rial: number;
      completed_insurance_only_waiver_snapshot_rial: number;
      snapshot_allocation_difference_rial: number;
      is_snapshot_reconciled: boolean;
      mode_d_included: boolean;
    };
    finance?: {
      payment_breakdown: PaymentBreakdownReport;
      ledger_reconciliation: {
        scope: 'all_time_current_projection';
        ledger_balance_delta_rial: number;
        account_projection_balance_rial: number;
        difference_rial: number;
        ledger_account_count: number;
        projection_account_count: number;
        unledgered_nonzero_account_count: number;
        is_reconciled: boolean;
      };
    };
  };
};

/** Read-only, permission-protected server financial report. Amounts are Rial. */
export const financeReportsApi = {
  clinic(query: PaymentBreakdownQuery & { sections: ClinicReportSection[] }): Promise<ClinicReport> {
    const params = new URLSearchParams({ sections: query.sections.join(',') });
    if (query.date_from) params.set('date_from', query.date_from);
    if (query.date_to) params.set('date_to', query.date_to);
    return apiRequest('api/v1/finance/reports/clinic/?' + params.toString());
  },
  paymentBreakdown(query: PaymentBreakdownQuery = {}): Promise<PaymentBreakdownReport> {
    return apiRequest(`api/v1/finance/reports/payment-breakdown/${queryString(query)}`);
  },
};


export type ApiZeroReceipt = {
  id: string;
  cash_amount_rial: number;
  card_amount_rial: number;
  net_amount_rial: number;
  reason: string;
  created_at: string;
};

export type ApiPatientDiscount = {
  tracking_code?: string|null;
  id: string;
  amount_rial: number;
  reason: string;
  created_at: string;
};

export type ApiInstallment = {
  id: string;
  sequence: number;
  due_date: string;
  amount_rial: number;
  paid_amount_rial: number;
  remaining_amount_rial: number;
  status: 'paid' | 'partial' | 'overdue' | 'unpaid' | 'cancelled';
  cancelled_amount_rial?:number;
  is_overdue: boolean;
  has_linked_receipts?: boolean;
};

export type ApiInstallmentSchedule = {
  id: string;
  plan_id: string;
  revision_number: number;
  is_current?:boolean;
  installment_count: number;
  installments: ApiInstallment[];
};

export type ApiInstallmentPaymentLink = {
  id:string; installment_id:string; plan_id:string; revision_id:string; sequence:number; due_date:string;
  amount_rial:number; receipt_id:string; tracking_serial:number|null; receipt_amount_rial:number;
  receipt_created_at:string; cash_amount_rial:number; card_amount_rial:number; transfer_amount_rial:number; salary_amount_rial:number;
};
export type ApiEligibleObligation = { id: string; amount_rial: number; max_principal_rial?: number; created_at: string };
export type InstallmentPaymentInput = Omit<PatientPaymentCreateInput, 'patient_id'> & {
  revision_id: string;
  installment_id?: string | null;
};

const patientFinancePath = (patientId: string) => 'api/v1/patients/' + encodeURIComponent(patientId) + '/';
const postJson = <T>(path: string, input: unknown): Promise<T> =>
  apiRequest(path, { method: 'POST', body: JSON.stringify(input) });

export const patientFinanceApi = {
  listZeroReceipts(patientId: string, page = 1): Promise<ApiPage<ApiZeroReceipt>> {
    return apiRequest(patientFinancePath(patientId) + 'zero-receipts/?page_size=20&page=' + page);
  },
  createZeroReceipt(patientId: string, input: { reason: string; source_key: string }): Promise<ApiZeroReceipt> {
    return postJson(patientFinancePath(patientId) + 'zero-receipts/', input);
  },
  listDiscounts(patientId: string, page = 1): Promise<ApiPage<ApiPatientDiscount>> {
    return apiRequest(patientFinancePath(patientId) + 'discounts/?page_size=20&page=' + page);
  },
  createDiscount(patientId: string, input: { amount_rial: number; reason: string; source_key: string }): Promise<ApiPatientDiscount> {
    return postJson(patientFinancePath(patientId) + 'discounts/', input);
  },
  listInstallments(patientId: string, page = 1, planId?:string, revisionId?:string): Promise<ApiPage<ApiInstallmentSchedule>> {
    return apiRequest(patientFinancePath(patientId) + 'installments/?page_size=20&page=' + page + (planId?'&plan_id='+encodeURIComponent(planId):'') + (planId&&revisionId?'&revision_id='+encodeURIComponent(revisionId):''));
  },
  listInstallmentPaymentLinks(patientId:string, query:{receipt_id:string}|{installment_id:string}, page=1):Promise<ApiPage<ApiInstallmentPaymentLink>> {
    return apiRequest(patientFinancePath(patientId)+'installment-payment-links/?'+new URLSearchParams({...query,page:String(page),page_size:'20'}));
  },
  listEligibleObligations(patientId: string, page = 1): Promise<ApiPage<ApiEligibleObligation>> {
    return apiRequest(patientFinancePath(patientId) + 'installments/eligible-obligations/?page_size=20&page=' + page);
  },
  getInstallmentCapacity(patientId: string): Promise<{ non_installment_debt_rial: number; balance_rial: number; installment_remaining_rial: number }> {
    return apiRequest(patientFinancePath(patientId) + 'installments/capacity/');
  },
  createInstallments(patientId: string, input: { principal_rial: number; creation_key: string; due_dates: string[]; notes?: string } | { obligation_entry_id: string; due_dates: string[]; principal_rial?: number; notes?: string }): Promise<{ plan_id: string }> {
    return postJson(patientFinancePath(patientId) + 'installments/create/', input);
  },
  cancelInstallment(patientId:string, planId:string, installmentId:string, input:{revision_id:string;reason:string}):Promise<{id:string;installment_id:string;cancelled_amount_rial:number;reason:string;cancelled_at:string}> {
    return postJson(patientFinancePath(patientId)+'installments/'+encodeURIComponent(planId)+'/installments/'+encodeURIComponent(installmentId)+'/cancel/',input);
  },
  payInstallment(patientId: string, planId: string, input: InstallmentPaymentInput): Promise<{
    ledger_entry_id: string; tracking_serial: number; amount_rial: number; mapping_ids: string[];
  }> {
    return postJson(patientFinancePath(patientId) + 'installments/' + encodeURIComponent(planId) + '/pay/', input);
  },
};
