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
  id: number;
  fdi_code: string;
  old_status: string;
  new_status: string;
  before_data: Record<string, unknown>;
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

export const treatmentsApi = {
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
