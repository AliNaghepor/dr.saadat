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
