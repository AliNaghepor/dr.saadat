import type { ApiTreatmentItem } from '../api/treatments';

const number = new Intl.NumberFormat('fa-IR', { maximumFractionDigits: 2 });

export function treatmentFranchiseLabel(item: Pick<ApiTreatmentItem, 'insurance_letter_snapshot'>): string {
  const saved = item.insurance_letter_snapshot?.franchise_percent;
  if (typeof saved !== 'number' && (typeof saved !== 'string' || saved.trim() === '')) return '—';
  const rate = Number(saved);
  return Number.isFinite(rate) && rate >= 0 && rate <= 100 ? number.format(rate) + '٪' : '—';
}
