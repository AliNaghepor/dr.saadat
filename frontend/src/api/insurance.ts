import { apiRequest } from './client';
import type { ApiPage } from './patients';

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

export const insuranceApi = {
  listInsurerTariffVersions(insurerId: string): Promise<ApiPage<ApiInsurerTariffVersion>> {
    const query = new URLSearchParams({ is_active: 'true', page: '1', page_size: '20' });
    return apiRequest(`api/v1/insurance/insurers/${encodeURIComponent(insurerId)}/tariff-versions/?${query.toString()}`);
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
