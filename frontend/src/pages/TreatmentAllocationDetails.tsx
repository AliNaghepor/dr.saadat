import type { ApiTreatmentItem } from '../api/treatments';

const number = new Intl.NumberFormat('fa-IR', { maximumFractionDigits: 2 });
const readAmount = (value: unknown) =>
  (typeof value === 'string' && value.trim() !== '' || typeof value === 'number') && Number.isFinite(Number(value))
    ? Number(value) : null;
const rial = (value: number) => number.format(value) + ' ریال';
const label = (value: unknown) => typeof value === 'string' ? value.trim() : '';

export function TreatmentAllocationDetails({ item, expanded = false }: { item: ApiTreatmentItem; expanded?: boolean }) {
  const snapshot = item.insurance_letter_snapshot ?? {};
  const alternative = item.insurance_alternative_tariff_snapshot ?? {};
  const legacy = item.insurance_alternative_snapshot ?? {};
  const hasAlternative = Boolean(item.insurance_alternative_tariff_item_id || item.insurance_alternative_id ||
    item.insurance_alternative_mapping_id || Object.keys(alternative).length || Object.keys(legacy).length);
  const title = label(alternative.description) || label(legacy.name) || label(legacy.description);
  const code = label(alternative.code) || label(legacy.code);
  const quotedAlternative = readAmount(alternative.price_rial);
  const appliedBase = readAmount(snapshot.insurance_base_amount_rial);
  const limitedToActual = hasAlternative && quotedAlternative !== null && appliedBase !== null && quotedAlternative > appliedBase;
  const calculation: Array<[string, number | null]> = [
    ...(limitedToActual ? [['مبلغ مصوب تعرفهٔ معادل', quotedAlternative] as [string, number]] : []),
    ['مبلغ مبنای بیمه', readAmount(snapshot.insurance_base_amount_rial) ?? readAmount(alternative.price_rial)],
    ['فرانشیز' + (readAmount(snapshot.franchise_percent) === null ? '' : ' (' + number.format(Number(snapshot.franchise_percent)) + '٪)'), readAmount(snapshot.franchise_amount_rial)],
    ['تفاوت تعرفهٔ اصلی و معادل', readAmount(snapshot.tariff_difference_patient_rial)],
    ['مازاد سقف معرفی‌نامه', readAmount(snapshot.cap_overage_rial)],
    ['پوشش حذف‌شده به‌دلیل سقف قیمت خدمت', readAmount(snapshot.actual_amount_limit_overage_rial)],
    ['تخفیف', readAmount(item.discount_amount)],
    ['سهم بخشوده‌شده (بدون ایجاد بدهی)', item.insurance_only ? readAmount(item.insurance_only_waiver_amount) : null],
  ];
  const positiveAdjustments = calculation.some(([, value], i) => i >= (limitedToActual ? 4 : 3) && value !== null && value > 0);
  if (!hasAlternative && !positiveAdjustments) return null;
  const breakdown = <div className="space-y-2 rounded-lg bg-[var(--surface-2)] p-2 text-xs font-normal text-[var(--text-primary)]">
    {hasAlternative && <p><strong>تعرفهٔ معادل بیمه:</strong> {title || 'ثبت شده'} {code && <>· <bdi>{code}</bdi></>}</p>}
    <dl className="space-y-1">
      {calculation.map(([key, value], i) => value !== null && (value > 0 || hasAlternative && i < (limitedToActual ? 4 : 3)) &&
        <div key={key} className="flex flex-wrap justify-between gap-x-3"><dt>{key}</dt><dd className="whitespace-nowrap"><bdi>{rial(value)}</bdi></dd></div>)}
    </dl>
    {hasAlternative && readAmount(snapshot.insurance_base_amount_rial) !== null &&
      readAmount(snapshot.franchise_amount_rial) !== null && <p className="leading-5 text-[var(--text-muted)]">
        {limitedToActual ? 'در این ثبتِ قدیمی، تعرفهٔ معادل گران‌تر بود و فرانشیز روی قیمت واقعی خدمت محاسبه شد.' : 'سهم بیمه از مبنای بیمه، پس از کسر فرانشیز و اعمال سقف‌ها محاسبه شده است.'}
        {!item.insurance_only && ' سهم بیمار = قیمت کل − سهم بیمه − تخفیف.'}
      </p>}
  </div>;
  if (expanded) return breakdown;
  return <details className="mt-1 min-w-[9rem]">
    <summary className="cursor-pointer text-xs text-[var(--text-primary)]">{hasAlternative ? 'معادل بیمه · ریز محاسبه' : 'ریز محاسبه'}</summary>
    {breakdown}
  </details>;
}
