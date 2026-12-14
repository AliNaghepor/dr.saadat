import { apiRequest } from './client';

export type ApiToothChartItem = {
  fdi_code: string;
  palmer_code: string;
  display_code: string;
  display_notation: 'fdi' | 'palmer';
  tooth_name: string;
  dentition: string;
  quadrant: string;
  position: number;
  status: string;
  recorded_on: string | null;
  note: string;
};

export type ApiToothStatusUpdate = {
  status: string;
  recorded_on?: string;
  note?: string;
};

export type ApiToothStatusHistory = {
  id: string;
  fdi_code: string;
  old_status: string;
  new_status: string;
  before_data: Record<string, unknown> | null;
  after_data: Record<string, unknown>;
  note: string;
  changed_by_id: number;
  changed_at: string;
};

export type ApiToothCatalogItem = {
  fdi_code: string;
  dentition: string;
  quadrant: string;
  position: number;
  palmer_code: string;
  tooth_name: string;
  display_code: string;
  display_notation: 'fdi' | 'palmer';
};

export type ApiTreatmentItem = {
  id: string;
  session_id: string;
  tariff_id: string | null;
  tariff_reference_id: string | null;
  primary_insurer_tariff_item_id?: string | null;
  tariff_snapshot: Record<string, unknown>;
  treatment_name_snapshot: string;
  treatment_code_snapshot: string;
  treatment_price_snapshot: string;
  insurance_alternative_id: string | null;
  insurance_alternative_snapshot: Record<string, unknown>;
  insurance_alternative_mapping_id: string | null;
  insurance_alternative_tariff_snapshot: Record<string, unknown>;
  insurance_alternative_tariff_item_id: string | null;
  insurance_letter_id: string | null;
  insurance_referral_id: string | null;
  insurance_letter_snapshot: Record<string, unknown>;
  insurance_only?: boolean;
  hidden_from_reception?: boolean;
  insurance_only_waiver_amount?: string;
  doctor_name?: string;
  doctor_id: string;
  assistant_user_id: number | null;
  discount_amount: string;
  discount_reason: string;
  insurance_share: string;
  patient_share: string;
  status: 'planned' | 'in_progress' | 'completed' | 'needs_correction' | 'stopped' | 'cancelled';
  note: string;
  is_manual: boolean;
  tooth_links: Array<{ fdi_code: string; palmer_code: string; tooth_name: string; surface_code: string; note: string }>;
  created_by_id: number;
  updated_by_id: number;
  created_at: string;
  updated_at: string;
};

export type ApiTreatmentSession = {
  tracking_code?: string|null;
  id: string;
  session_number: string;
  patient_id: string;
  appointment_id: string | null;
  session_date: string;
  status: 'open' | 'in_progress' | 'completed' | 'cancelled';
  note: string;
  items: ApiTreatmentItem[];
  created_by_id: number;
  updated_by_id: number;
  created_at: string;
  updated_at: string;
};

export type ApiTreatmentSessionPage = {
  count: number;
  next: string | null;
  previous: string | null;
  results: ApiTreatmentSession[];
};

export type ApiTreatmentSessionCreateInput = {
  patient_id: string;
  appointment_id?: string | null;
  session_date?: string;
  note?: string;
  initial_item?: ApiTreatmentItemCreateInput;
};

export type ApiTreatmentSessionUpdateInput = {
  status?: ApiTreatmentSession['status'];
  note?: string;
};

export type ApiTreatmentItemCreateInput = {
  doctor_id: string;
  note?: string;
  insurance_referral_id?: string;
  insurance_alternative_tariff_item_id?: string;
  confirm_referral_cap_overflow?: boolean;
  insurance_only?: boolean;
  hidden_from_reception?: boolean;
  tooth_links?: Array<{ fdi_code: string }>;
  assistant_user_id?: number;
  discount_amount?: string;
  discount_reason?: string;
} & (
  | { tariff_reference_id: string }
  | { primary_insurer_tariff_item_id: string }
  | { treatment_name_snapshot: string; treatment_price_snapshot: string }
);

export type ApiTreatmentItemUpdateInput = {
  status?: ApiTreatmentItem['status'];
  note?: string;
  hidden_from_reception?: boolean;
};

export const treatmentsApi = {
  listSessions(params: { patient_id?: string; session_date?: string; status?: ApiTreatmentSession['status']; page?: number; page_size?: number }): Promise<ApiTreatmentSessionPage> {
    const query = new URLSearchParams();
    if (params.patient_id) query.set('patient_id', params.patient_id);
    if (params.session_date) query.set('session_date', params.session_date);
    if (params.status) query.set('status', params.status);
    if (params.page) query.set('page', String(params.page));
    if (params.page_size) query.set('page_size', String(params.page_size));
    return apiRequest(`api/v1/treatments/sessions/?${query.toString()}`);
  },
  getSession(sessionId: string): Promise<ApiTreatmentSession> {
    return apiRequest(`api/v1/treatments/sessions/${encodeURIComponent(sessionId)}/`);
  },
  createSession(input: ApiTreatmentSessionCreateInput): Promise<ApiTreatmentSession> {
    return apiRequest('api/v1/treatments/sessions/', { method: 'POST', body: JSON.stringify(input) });
  },
  updateSession(sessionId: string, input: ApiTreatmentSessionUpdateInput): Promise<ApiTreatmentSession> {
    return apiRequest(`api/v1/treatments/sessions/${encodeURIComponent(sessionId)}/`, { method: 'PATCH', body: JSON.stringify(input) });
  },
  listItems(sessionId: string): Promise<ApiTreatmentItem[]> {
    return apiRequest(`api/v1/treatments/sessions/${encodeURIComponent(sessionId)}/items/`);
  },
  createItem(sessionId: string, input: ApiTreatmentItemCreateInput): Promise<ApiTreatmentItem> {
    return apiRequest(`api/v1/treatments/sessions/${encodeURIComponent(sessionId)}/items/`, { method: 'POST', body: JSON.stringify(input) });
  },
  updateItem(itemId: string, input: ApiTreatmentItemUpdateInput): Promise<ApiTreatmentItem> {
    return apiRequest(`api/v1/treatments/items/${encodeURIComponent(itemId)}/`, { method: 'PATCH', body: JSON.stringify(input) });
  },
  getSessionHistory(sessionId: string): Promise<{ session_history: Array<Record<string, unknown>>; item_history: Array<{ treatment_item_id: string; history: Array<Record<string, unknown>> }> }> {
    return apiRequest(`api/v1/treatments/sessions/${encodeURIComponent(sessionId)}/history/`);
  },
  getToothChart(patientId: string): Promise<ApiToothChartItem[]> {
    return apiRequest(`api/v1/treatments/patients/${encodeURIComponent(patientId)}/tooth-chart/`);
  },
  updateToothStatus(patientId: string, fdiCode: string, input: ApiToothStatusUpdate): Promise<{ fdi_code: string; status: string; recorded_on: string; note: string }> {
    return apiRequest(`api/v1/treatments/patients/${encodeURIComponent(patientId)}/teeth/${encodeURIComponent(fdiCode)}/status/`, {
      method: 'PATCH',
      body: JSON.stringify(input),
    });
  },
  getToothStatusHistory(patientId: string, fdiCode: string): Promise<ApiToothStatusHistory[]> {
    return apiRequest(`api/v1/treatments/patients/${encodeURIComponent(patientId)}/teeth/${encodeURIComponent(fdiCode)}/history/`);
  },
  getToothCatalog(): Promise<ApiToothCatalogItem[]> {
    return apiRequest('api/v1/treatments/teeth/');
  },
  getDentalNotation(): Promise<{ notation: 'fdi' | 'palmer' }> {
    return apiRequest('api/v1/treatments/preferences/dental-notation/');
  },
  updateDentalNotation(notation: 'fdi' | 'palmer'): Promise<{ notation: 'fdi' | 'palmer' }> {
    return apiRequest('api/v1/treatments/preferences/dental-notation/', {
      method: 'PUT',
      body: JSON.stringify({ notation }),
    });
  },
};
