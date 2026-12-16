import { apiRequest } from './client';

export type ApiWorkdaySnapshot = {
  id: string;
  version: number;
  totals: Record<string, number | string>;
  sha256: string;
  captured_at: string;
};

export type ApiWorkday = {
  id: string;
  business_date: string;
  state: 'open' | 'closed';
  opened_at: string;
  closed_at: string | null;
  closed_by_label_snapshot: string;
  reopened_by?: number | null;
  reopen_reason: string;
  latest_snapshot: ApiWorkdaySnapshot | null;
};

export type ApiWorkdayCloseResult = {
  business_date: string;
  state: 'closed';
  snapshot: ApiWorkdaySnapshot;
};

export type ApiWorkdayReopenResult = {
  business_date: string;
  state: 'open';
  reason: string;
};

export type WorkdayCloseInput = {
  business_date?: string;
  cash_counted_rial?: number;
  cash_variance_reason?: string;
};

export type WorkdayReopenInput = {
  business_date: string;
  reason: string;
};

/**
 * Workday lifecycle endpoints are server-authoritative. In particular, the
 * client must never calculate or preview closing totals locally.
 */
export const workdaysApi = {
  current(): Promise<ApiWorkday> {
    return apiRequest<ApiWorkday>('api/v1/workdays/current/');
  },

  byDate(businessDate: string): Promise<ApiWorkday> {
    return apiRequest<ApiWorkday>(`api/v1/workdays/${encodeURIComponent(businessDate)}/`);
  },

  close(input: WorkdayCloseInput = {}): Promise<ApiWorkdayCloseResult> {
    return apiRequest<ApiWorkdayCloseResult>('api/v1/workdays/close/', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  reopen(input: WorkdayReopenInput): Promise<ApiWorkdayReopenResult> {
    return apiRequest<ApiWorkdayReopenResult>('api/v1/workdays/reopen/', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },
};
